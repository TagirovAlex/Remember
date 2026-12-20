import hashlib
import time as time_module
from datetime import UTC, date, datetime, timedelta

import httpx
import itsdangerous.timed as timed_mod
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.auth import create_session_cookie, ensure_admin_user, get_session_secret
from app.bot.manager import bot_manager
from app.config import settings
from app.db import get_session
from app.factory import create_app
from app.models import Base, Device, OneTimeExpense, Reminder, Server, Subscription, User
from app.ratelimit import login_limiter, rate_limiter, refresh_limiter, totp_limiter
from app.security import hash_password
from app.services import settings as settings_svc
from app.services import twofactor
from tools.totp.totp import STEP, code_at

PASSWORD = "secret-pass"
AUTH = "Authorization"


@pytest.fixture(autouse=True)
def _reset_api_limiter():
    """Keep the API limiters from leaking across tests."""
    for limiter in (rate_limiter, login_limiter, totp_limiter, refresh_limiter):
        limiter.reset()
    yield
    for limiter in (rate_limiter, login_limiter, totp_limiter, refresh_limiter):
        limiter.reset()


@pytest.fixture
async def engine() -> AsyncEngine:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield engine
    await engine.dispose()


@pytest.fixture
async def session_factory(engine):
    return async_sessionmaker(engine, expire_on_commit=False)


@pytest.fixture
async def app(engine, session_factory, monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "admin_password", PASSWORD)
    monkeypatch.setattr(settings, "database_path", str(tmp_path / "test.db"))

    async def override_get_session():
        async with session_factory() as session:
            yield session

    application = create_app()
    application.dependency_overrides[get_session] = override_get_session
    async with session_factory() as session:
        await ensure_admin_user(session)
    yield application
    application.dependency_overrides.clear()


@pytest.fixture
async def client(app) -> httpx.AsyncClient:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


def _auth(token: str) -> dict:
    return {AUTH: f"Bearer {token}"}


async def _token(client: httpx.AsyncClient, username: str = "admin", password: str = PASSWORD) -> str:
    response = await client.post(
        "/api/v1/auth/login", json={"username": username, "password": password}
    )
    assert response.status_code == 200
    return response.json()["access_token"]


async def _add_user(session_factory, username: str, password: str) -> int:
    async with session_factory() as session:
        user = User(
            username=username,
            password_hash=hash_password(password),
            role="user",
            is_active=True,
        )
        session.add(user)
        await session.commit()
        await session.refresh(user)
        return user.id


async def _enable_2fa(session_factory, username: str = "admin") -> str:
    """Create and confirm a real TOTP secret under the isolated tmp database."""
    async with session_factory() as session:
        user = await session.scalar(select(User).where(User.username == username))
        user_id = user.id
    totp = twofactor.active(user_id)
    setup = totp.begin_setup(username)
    step = int(time_module.time()) // STEP
    assert totp.confirm_setup(setup, code_at(setup["secret"], step))
    return setup["secret"]


def _next_code(secret: str) -> str:
    """A code for the next TOTP step (confirmation consumed the current one)."""
    return code_at(secret, int(time_module.time()) // STEP + 1)


SERVER_PAYLOAD = {
    "name": "gpu-1",
    "kind": "gpu",
    "provider": "Hetzner",
    "amount_rub": 12000,
    "period": "monthly",
    "next_due": "2027-01-10",
    "is_active": True,
}

SUBSCRIPTION_PAYLOAD = {
    "name": "Netflix",
    "provider": "Netflix",
    "amount_rub": 900,
    "period": "monthly",
    "next_due": "2027-01-20",
    "status": "active",
}

EXPENSE_PAYLOAD = {
    "title": "Mouse",
    "amount_rub": 150,
    "paid_date": "2026-12-01",
    "category": "Hardware",
}

REMINDER_PAYLOAD = {
    "title": "Renew domain",
    "start_date": "2030-01-01",
    "start_time": "09:00",
    "recurrence": "once",
}


async def test_login_returns_bearer_token_and_me(client):
    response = await client.post(
        "/api/v1/auth/login", json={"username": "admin", "password": PASSWORD}
    )
    assert response.status_code == 200
    data = response.json()
    assert data["token_type"] == "bearer"
    assert data["expires_in"] > 0
    assert data["access_token"]

    me = await client.get("/api/v1/me", headers=_auth(data["access_token"]))
    assert me.status_code == 200
    profile = me.json()
    assert profile["username"] == "admin"
    assert profile["role"] == "admin"
    assert profile["theme"] == "ops"
    assert profile["telegram_id_confirmed"] is False


async def test_login_rejects_bad_password(client):
    response = await client.post(
        "/api/v1/auth/login", json={"username": "admin", "password": "wrong"}
    )
    assert response.status_code == 401
    assert "detail" in response.json()


async def test_login_with_2fa_returns_challenge_and_real_code(
    client, session_factory
):
    secret = await _enable_2fa(session_factory)
    login = await client.post(
        "/api/v1/auth/login",
        json={
            "username": "admin",
            "password": PASSWORD,
            "device_name": "Pixel",
            "remember_device": True,
        },
    )
    assert login.status_code == 202
    data = login.json()
    assert data["status"] == "2fa_required"
    assert data["challenge"]
    assert "device_token" not in data

    code = _next_code(secret)
    second = await client.post(
        "/api/v1/auth/2fa",
        json={
            "challenge": data["challenge"],
            "code": code,
            "device_name": "Pixel",
            "remember_device": True,
        },
    )
    assert second.status_code == 200
    token = second.json()["access_token"]
    assert second.json()["device_token"]
    assert second.json()["device_id"]
    assert (await client.get("/api/v1/me", headers=_auth(token))).status_code == 200

    replay = await client.post(
        "/api/v1/auth/2fa",
        json={"challenge": data["challenge"], "code": code},
    )
    assert replay.status_code == 401


async def test_2fa_wrong_code_rejected(client, session_factory):
    secret = await _enable_2fa(session_factory)
    login = await client.post(
        "/api/v1/auth/login", json={"username": "admin", "password": PASSWORD}
    )
    challenge = login.json()["challenge"]
    valid = code_at(secret, int(time_module.time()) // STEP + 1)
    wrong = "000000" if valid != "000000" else "111111"
    response = await client.post(
        "/api/v1/auth/2fa", json={"challenge": challenge, "code": wrong}
    )
    assert response.status_code == 401
    assert "detail" in response.json()


async def test_2fa_invalid_challenge_rejected(client):
    response = await client.post(
        "/api/v1/auth/2fa", json={"challenge": "broken", "code": "123456"}
    )
    assert response.status_code == 401


async def test_me_requires_bearer(client):
    assert (await client.get("/api/v1/me")).status_code == 401
    bad = await client.get("/api/v1/me", headers=_auth("broken-token"))
    assert bad.status_code == 401


async def test_expired_bearer_rejected(client, session_factory, monkeypatch):
    async with session_factory() as session:
        secret = await get_session_secret(session)
        admin = await session.scalar(select(User).where(User.username == "admin"))
        token = create_session_cookie(
            secret, admin.id, admin.session_epoch, 3600, typ="api"
        )
    real_time = time_module.time
    monkeypatch.setattr(timed_mod.time, "time", lambda: real_time() + 7200)
    response = await client.get("/api/v1/me", headers=_auth(token))
    assert response.status_code == 401


async def test_bearer_user_wins_over_other_users_cookie(client, session_factory):
    await _add_user(session_factory, "alice", "alice-pass")
    login = await client.post(
        "/login", data={"username": "admin", "password": PASSWORD}
    )
    assert login.status_code == 303
    alice_token = await _token(client, "alice", "alice-pass")
    response = await client.get("/api/v1/me", headers=_auth(alice_token))
    assert response.status_code == 200
    assert response.json()["username"] == "alice"


async def test_invalid_bearer_does_not_fall_back_to_cookie(client):
    login = await client.post(
        "/login", data={"username": "admin", "password": PASSWORD}
    )
    assert login.status_code == 303
    assert client.cookies.get("remember_sid")

    response = await client.get("/api/v1/me", headers=_auth("broken-token"))
    assert response.status_code == 401


async def test_login_without_remember_device_returns_no_device_token(client):
    response = await client.post(
        "/api/v1/auth/login",
        json={
            "username": "admin",
            "password": PASSWORD,
            "remember_device": False,
        },
    )
    assert response.status_code == 200
    data = response.json()
    assert "device_token" not in data
    assert "device_id" not in data


async def test_device_token_is_stored_as_sha256(client, session_factory):
    login = await client.post(
        "/api/v1/auth/login",
        json={"username": "admin", "password": PASSWORD},
    )
    data = login.json()
    async with session_factory() as session:
        device = await session.get(Device, data["device_id"])
        assert device.token_hash != data["device_token"]
        expected = hashlib.sha256(data["device_token"].encode("utf-8")).hexdigest()
        assert device.token_hash == expected


async def test_device_token_refreshes_without_password(client):
    login = await client.post(
        "/api/v1/auth/login",
        json={
            "username": "admin",
            "password": PASSWORD,
            "device_name": "Pixel",
            "remember_device": True,
        },
    )
    data = login.json()
    device_token = data["device_token"]
    device_id = data["device_id"]
    assert device_token

    headers = {
        **_auth(data["access_token"]),
        "X-Device-Token": device_token,
    }
    listing = await client.get("/api/v1/devices", headers=headers)
    assert listing.status_code == 200
    devices = listing.json()["items"]
    assert listing.json()["total"] == 1
    assert devices[0]["id"] == device_id
    assert devices[0]["name"] == "Pixel"
    assert devices[0]["current"] is True

    refreshed = await client.post(
        "/api/v1/auth/refresh", json={"device_token": device_token}
    )
    assert refreshed.status_code == 200
    new_token = refreshed.json()["access_token"]
    assert refreshed.json()["expires_in"] > 0
    assert (await client.get("/api/v1/me", headers=_auth(new_token))).status_code == 200

    revoke = await client.delete(
        f"/api/v1/devices/{device_id}", headers=_auth(new_token)
    )
    assert revoke.status_code == 200
    blocked = await client.post(
        "/api/v1/auth/refresh", json={"device_token": device_token}
    )
    assert blocked.status_code == 401


async def test_expired_device_token_rejected(client, session_factory):
    login = await client.post(
        "/api/v1/auth/login",
        json={"username": "admin", "password": PASSWORD},
    )
    data = login.json()
    async with session_factory() as session:
        device = await session.get(Device, data["device_id"])
        device.expires_at = datetime.now(UTC) - timedelta(minutes=1)
        await session.commit()
    response = await client.post(
        "/api/v1/auth/refresh", json={"device_token": data["device_token"]}
    )
    assert response.status_code == 401


async def test_session_epoch_change_invalidates_device_token(
    client, session_factory
):
    login = await client.post(
        "/api/v1/auth/login",
        json={"username": "admin", "password": PASSWORD},
    )
    data = login.json()
    async with session_factory() as session:
        device = await session.get(Device, data["device_id"])
        admin = await session.get(User, device.user_id)
        admin.session_epoch += 1
        await session.commit()
    response = await client.post(
        "/api/v1/auth/refresh", json={"device_token": data["device_token"]}
    )
    assert response.status_code == 401


async def test_foreign_device_is_hidden_and_not_revocable(client, session_factory):
    await _add_user(session_factory, "alice", "alice-pass")
    alice_login = await client.post(
        "/api/v1/auth/login",
        json={"username": "alice", "password": "alice-pass"},
    )
    alice_device_id = alice_login.json()["device_id"]

    headers = _auth(await _token(client))
    listing = await client.get("/api/v1/devices", headers=headers)
    ids = [item["id"] for item in listing.json()["items"]]
    assert alice_device_id not in ids
    assert (
        await client.delete(f"/api/v1/devices/{alice_device_id}", headers=headers)
    ).status_code == 404


async def test_foreign_entities_are_hidden(client, session_factory):
    alice_id = await _add_user(session_factory, "alice", "alice-pass")
    async with session_factory() as session:
        server = Server(
            name="alice-server",
            kind="gpu",
            provider="Hetzner",
            amount_rub=1000,
            period="monthly",
            next_due=date(2027, 1, 1),
            is_active=True,
            owner_id=alice_id,
        )
        session.add(server)
        await session.commit()
        await session.refresh(server)
        alice_server_id = server.id

    headers = _auth(await _token(client))
    assert (
        await client.get(f"/api/v1/servers/{alice_server_id}", headers=headers)
    ).status_code == 404
    assert (
        await client.patch(
            f"/api/v1/servers/{alice_server_id}",
            json={"name": "hacked"},
            headers=headers,
        )
    ).status_code == 404
    assert (
        await client.post(
            f"/api/v1/servers/{alice_server_id}/pay", json={}, headers=headers
        )
    ).status_code == 404
    assert (
        await client.delete(f"/api/v1/servers/{alice_server_id}", headers=headers)
    ).status_code == 404

    listing = await client.get("/api/v1/servers", headers=headers)
    ids = [item["id"] for item in listing.json()["items"]]
    assert alice_server_id not in ids


async def test_foreign_subscription_expense_and_reminder_are_hidden(
    client, session_factory
):
    alice_id = await _add_user(session_factory, "alice", "alice-pass")
    async with session_factory() as session:
        sub = Subscription(
            name="alice-sub",
            provider="Netflix",
            amount_rub=900,
            period="monthly",
            next_due=date(2027, 1, 1),
            status="active",
            owner_id=alice_id,
        )
        expense = OneTimeExpense(
            title="alice-expense",
            amount_rub=100,
            paid_date=date(2026, 12, 1),
            owner_id=alice_id,
        )
        reminder = Reminder(
            title="alice-reminder",
            start_at=datetime(2030, 1, 1, 9, tzinfo=UTC),
            next_at=datetime(2030, 1, 1, 9, tzinfo=UTC),
            recurrence="once",
            is_active=True,
            owner_id=alice_id,
        )
        session.add_all([sub, expense, reminder])
        await session.commit()
        await session.refresh(sub)
        await session.refresh(expense)
        await session.refresh(reminder)
        sub_id, expense_id, reminder_id = sub.id, expense.id, reminder.id

    headers = _auth(await _token(client))
    for path in (
        f"/api/v1/subscriptions/{sub_id}",
        f"/api/v1/expenses/{expense_id}",
        f"/api/v1/reminders/{reminder_id}",
    ):
        assert (await client.get(path, headers=headers)).status_code == 404
        assert (await client.delete(path, headers=headers)).status_code == 404

    sub_ids = [
        item["id"]
        for item in (
            await client.get("/api/v1/subscriptions", headers=headers)
        ).json()["items"]
    ]
    expense_ids = [
        item["id"]
        for item in (
            await client.get("/api/v1/expenses", headers=headers)
        ).json()["items"]
    ]
    reminder_ids = [
        item["id"]
        for item in (
            await client.get("/api/v1/reminders", headers=headers)
        ).json()["items"]
    ]
    assert sub_id not in sub_ids
    assert expense_id not in expense_ids
    assert reminder_id not in reminder_ids


async def test_server_crud(client):
    headers = _auth(await _token(client))
    created = await client.post("/api/v1/servers", json=SERVER_PAYLOAD, headers=headers)
    assert created.status_code == 201
    server = created.json()
    server_id = server["id"]
    assert server["name"] == "gpu-1"
    assert server["next_due"] == "2027-01-10"

    listing = await client.get("/api/v1/servers", headers=headers)
    assert listing.json()["total"] == 1

    detail = await client.get(f"/api/v1/servers/{server_id}", headers=headers)
    assert detail.status_code == 200
    assert detail.json()["id"] == server_id

    patched = await client.patch(
        f"/api/v1/servers/{server_id}",
        json={"amount_rub": 15000, "is_active": False},
        headers=headers,
    )
    assert patched.status_code == 200
    assert patched.json()["amount_rub"] == 15000
    assert patched.json()["is_active"] is False
    assert patched.json()["name"] == "gpu-1"

    deleted = await client.delete(f"/api/v1/servers/{server_id}", headers=headers)
    assert deleted.status_code == 200
    assert (
        await client.get(f"/api/v1/servers/{server_id}", headers=headers)
    ).status_code == 404


async def test_subscription_crud(client):
    headers = _auth(await _token(client))
    created = await client.post(
        "/api/v1/subscriptions", json=SUBSCRIPTION_PAYLOAD, headers=headers
    )
    assert created.status_code == 201
    sub_id = created.json()["id"]

    patched = await client.patch(
        f"/api/v1/subscriptions/{sub_id}",
        json={"status": "paused", "notes": "on hold"},
        headers=headers,
    )
    assert patched.status_code == 200
    assert patched.json()["status"] == "paused"
    assert patched.json()["notes"] == "on hold"

    listing = await client.get("/api/v1/subscriptions", headers=headers)
    assert listing.json()["total"] == 1

    assert (
        await client.delete(f"/api/v1/subscriptions/{sub_id}", headers=headers)
    ).status_code == 200


async def test_patch_rejects_null_for_required_flags(client):
    headers = _auth(await _token(client))
    server = await client.post("/api/v1/servers", json=SERVER_PAYLOAD, headers=headers)
    server_id = server.json()["id"]
    response = await client.patch(
        f"/api/v1/servers/{server_id}", json={"is_active": None}, headers=headers
    )
    assert response.status_code == 422

    sub = await client.post(
        "/api/v1/subscriptions", json=SUBSCRIPTION_PAYLOAD, headers=headers
    )
    sub_id = sub.json()["id"]
    for field in ("status", "auto_renewal"):
        response = await client.patch(
            f"/api/v1/subscriptions/{sub_id}",
            json={field: None},
            headers=headers,
        )
        assert response.status_code == 422


async def test_rename_to_taken_name_returns_409(client):
    headers = _auth(await _token(client))
    first = await client.post(
        "/api/v1/servers", json={**SERVER_PAYLOAD, "name": "first"}, headers=headers
    )
    second = await client.post(
        "/api/v1/servers", json={**SERVER_PAYLOAD, "name": "second"}, headers=headers
    )
    assert first.status_code == 201 and second.status_code == 201
    response = await client.patch(
        f"/api/v1/servers/{second.json()['id']}",
        json={"name": "first"},
        headers=headers,
    )
    assert response.status_code == 409


async def test_expense_crud(client):
    headers = _auth(await _token(client))
    created = await client.post(
        "/api/v1/expenses", json=EXPENSE_PAYLOAD, headers=headers
    )
    assert created.status_code == 201
    expense_id = created.json()["id"]

    detail = await client.get(f"/api/v1/expenses/{expense_id}", headers=headers)
    assert detail.json()["title"] == "Mouse"

    patched = await client.patch(
        f"/api/v1/expenses/{expense_id}",
        json={"amount_rub": 200},
        headers=headers,
    )
    assert patched.json()["amount_rub"] == 200

    listing = await client.get("/api/v1/expenses", headers=headers)
    assert listing.json()["total"] == 1

    assert (
        await client.delete(f"/api/v1/expenses/{expense_id}", headers=headers)
    ).status_code == 200


async def test_reminder_crud_and_toggle(client):
    headers = _auth(await _token(client))
    created = await client.post(
        "/api/v1/reminders", json=REMINDER_PAYLOAD, headers=headers
    )
    assert created.status_code == 201
    reminder = created.json()
    reminder_id = reminder["id"]
    assert reminder["next_at"] is not None
    assert reminder["is_active"] is True

    patched = await client.patch(
        f"/api/v1/reminders/{reminder_id}",
        json={"title": "Renew TLS"},
        headers=headers,
    )
    assert patched.status_code == 200
    assert patched.json()["title"] == "Renew TLS"

    paused = await client.post(
        f"/api/v1/reminders/{reminder_id}/toggle", headers=headers
    )
    assert paused.status_code == 200
    assert paused.json()["is_active"] is False

    resumed = await client.post(
        f"/api/v1/reminders/{reminder_id}/toggle", headers=headers
    )
    assert resumed.json()["is_active"] is True

    listing = await client.get("/api/v1/reminders", headers=headers)
    assert listing.json()["total"] == 1

    assert (
        await client.delete(f"/api/v1/reminders/{reminder_id}", headers=headers)
    ).status_code == 200


async def test_archived_reminders_listing_and_guards(client, session_factory):
    headers = _auth(await _token(client))
    alice_id = await _add_user(session_factory, "alice", "alice-pass")
    now = datetime.now(UTC)
    async with session_factory() as session:
        admin = await session.scalar(select(User).where(User.username == "admin"))
        active = Reminder(
            owner_id=admin.id,
            title="Активное",
            notes="заметка",
            start_at=now + timedelta(days=1),
            next_at=now + timedelta(days=1),
            recurrence="weekly",
            weekdays="0,2,4",
        )
        older = Reminder(
            owner_id=admin.id,
            title="Старое архивное",
            notes="старые заметки",
            start_at=now - timedelta(days=10),
            next_at=now - timedelta(days=10),
            recurrence="monthly",
            month_day=15,
            is_active=False,
            archived_at=now - timedelta(days=2),
        )
        newer = Reminder(
            owner_id=admin.id,
            title="Новое архивное",
            notes="новые заметки",
            start_at=now - timedelta(days=3),
            next_at=now - timedelta(days=3),
            recurrence="interval",
            interval_days=5,
            is_active=False,
            archived_at=now - timedelta(days=1),
        )
        foreign = Reminder(
            owner_id=alice_id,
            title="Чужое архивное",
            start_at=now - timedelta(days=3),
            next_at=now - timedelta(days=3),
            recurrence="once",
            is_active=False,
            archived_at=now,
        )
        session.add_all([active, older, newer, foreign])
        await session.commit()
        active_id, older_id, newer_id, foreign_id = (
            active.id,
            older.id,
            newer.id,
            foreign.id,
        )

    listing = await client.get("/api/v1/reminders", headers=headers)
    assert listing.status_code == 200
    listed = listing.json()["items"]
    listed_ids = [item["id"] for item in listed]
    assert active_id in listed_ids
    assert older_id not in listed_ids
    assert newer_id not in listed_ids
    active_item = next(item for item in listed if item["id"] == active_id)
    assert active_item["weekdays"] == [0, 2, 4]
    assert active_item["archived_at"] is None

    archive = await client.get("/api/v1/reminders/archive", headers=headers)
    assert archive.status_code == 200
    payload = archive.json()
    assert payload["total"] == 2
    assert [item["id"] for item in payload["items"]] == [newer_id, older_id]
    newest = payload["items"][0]
    assert newest["archived_at"] is not None
    assert newest["archived_at"].endswith("Z")
    assert newest["notes"] == "новые заметки"
    assert newest["recurrence"] == "interval"
    assert newest["interval_days"] == 5
    assert payload["items"][1]["weekdays"] == []
    assert payload["items"][1]["month_day"] == 15

    detail = await client.get(f"/api/v1/reminders/{newer_id}", headers=headers)
    assert detail.status_code == 200
    assert detail.json()["archived_at"] is not None

    patched = await client.patch(
        f"/api/v1/reminders/{newer_id}",
        json={"title": "Нельзя"},
        headers=headers,
    )
    assert patched.status_code == 409
    assert patched.json()["detail"] == "Напоминание в архиве"

    toggled = await client.post(
        f"/api/v1/reminders/{newer_id}/toggle", headers=headers
    )
    assert toggled.status_code == 409
    assert toggled.json()["detail"] == "Напоминание в архиве"

    assert (
        await client.delete(f"/api/v1/reminders/{foreign_id}", headers=headers)
    ).status_code == 404
    assert (
        await client.patch(
            f"/api/v1/reminders/{foreign_id}", json={"title": "x"}, headers=headers
        )
    ).status_code == 404

    deleted = await client.delete(f"/api/v1/reminders/{newer_id}", headers=headers)
    assert deleted.status_code == 200
    assert (
        await client.get(f"/api/v1/reminders/{newer_id}", headers=headers)
    ).status_code == 404
    remaining = await client.get("/api/v1/reminders/archive", headers=headers)
    assert [item["id"] for item in remaining.json()["items"]] == [older_id]


async def test_toggle_exhausted_once_archives(client, session_factory):
    headers = _auth(await _token(client))
    now = datetime.now(UTC)
    async with session_factory() as session:
        admin = await session.scalar(select(User).where(User.username == "admin"))
        reminder = Reminder(
            owner_id=admin.id,
            title="Завершённое",
            start_at=now - timedelta(days=1),
            next_at=now - timedelta(days=1),
            recurrence="once",
            is_active=False,
        )
        session.add(reminder)
        await session.commit()
        reminder_id = reminder.id

    toggled = await client.post(
        f"/api/v1/reminders/{reminder_id}/toggle", headers=headers
    )
    assert toggled.status_code == 200
    assert toggled.json()["is_active"] is False
    assert toggled.json()["archived_at"] is not None

    again = await client.post(
        f"/api/v1/reminders/{reminder_id}/toggle", headers=headers
    )
    assert again.status_code == 409


async def test_payment_is_idempotent_same_day(client):
    headers = _auth(await _token(client))
    created = await client.post(
        "/api/v1/servers",
        json={**SERVER_PAYLOAD, "name": "pay-me", "next_due": "2026-09-16"},
        headers=headers,
    )
    server_id = created.json()["id"]

    first = await client.post(
        f"/api/v1/servers/{server_id}/pay",
        json={"amount_rub": 950, "notes": "card"},
        headers=headers,
    )
    assert first.status_code == 200
    first_data = first.json()
    assert first_data["already"] is False
    assert first_data["payment"]["amount_rub"] == 950
    assert first_data["new_next_due"] == "2026-10-16"

    body = {"amount_rub": 950, "notes": "card"}
    second = await client.post(
        f"/api/v1/servers/{server_id}/pay", json=body, headers=headers
    )
    assert second.status_code == 200
    assert second.json()["already"] is True
    assert second.json()["payment"]["id"] == first_data["payment"]["id"]
    assert second.json()["payment"]["amount_rub"] == 950
    assert second.json()["new_next_due"] == "2026-10-16"

    detail = await client.get(f"/api/v1/servers/{server_id}", headers=headers)
    assert detail.json()["amount_rub"] == 12000

    payments = await client.get("/api/v1/payments", headers=headers)
    assert payments.json()["total"] == 1
    item = payments.json()["items"][0]
    assert item["target_name"] == "pay-me"
    assert item["paid_by_username"] == "admin"


async def test_paid_date_in_body_is_ignored(client):
    headers = _auth(await _token(client))
    created = await client.post(
        "/api/v1/servers",
        json={**SERVER_PAYLOAD, "name": "date-proof", "next_due": "2026-09-16"},
        headers=headers,
    )
    server_id = created.json()["id"]
    first = await client.post(
        f"/api/v1/servers/{server_id}/pay",
        json={"paid_date": "2026-09-16"},
        headers=headers,
    )
    assert first.status_code == 200
    assert first.json()["new_next_due"] == "2026-10-16"
    second = await client.post(
        f"/api/v1/servers/{server_id}/pay",
        json={"paid_date": "2026-09-17"},
        headers=headers,
    )
    assert second.json()["already"] is True
    assert second.json()["new_next_due"] == "2026-10-16"


async def test_api_validation_error_detail_is_string(client):
    headers = _auth(await _token(client))
    response = await client.post(
        "/api/v1/servers", json={"name": ""}, headers=headers
    )
    assert response.status_code == 422
    assert isinstance(response.json()["detail"], str)


async def test_duplicate_name_returns_409(client):
    headers = _auth(await _token(client))
    first = await client.post("/api/v1/servers", json=SERVER_PAYLOAD, headers=headers)
    assert first.status_code == 201
    second = await client.post("/api/v1/servers", json=SERVER_PAYLOAD, headers=headers)
    assert second.status_code == 409
    assert "detail" in second.json()

    sub = {**SUBSCRIPTION_PAYLOAD, "name": "dup-sub"}
    assert (
        await client.post("/api/v1/subscriptions", json=sub, headers=headers)
    ).status_code == 201
    duplicate = await client.post(
        "/api/v1/subscriptions", json=sub, headers=headers
    )
    assert duplicate.status_code == 409


async def test_dashboard_summary(client):
    headers = _auth(await _token(client))
    await client.post(
        "/api/v1/servers",
        json={**SERVER_PAYLOAD, "name": "old-server", "next_due": "2000-01-01"},
        headers=headers,
    )
    await client.post(
        "/api/v1/subscriptions",
        json={
            **SUBSCRIPTION_PAYLOAD,
            "name": "old-sub",
            "next_due": "2000-01-01",
        },
        headers=headers,
    )

    response = await client.get("/api/v1/dashboard", headers=headers)
    assert response.status_code == 200
    data = response.json()
    assert data["total_overdue"] == 12900
    assert data["active_servers"] == 1
    assert data["active_subscriptions"] == 1
    assert data["upcoming"] == []
    assert data["reminders_upcoming"] == []
    for key in ("total_today", "total_soon"):
        assert key in data


async def test_login_is_rate_limited(client):
    for _ in range(10):
        response = await client.post(
            "/api/v1/auth/login",
            json={"username": "admin", "password": "wrong"},
        )
        assert response.status_code == 401
    blocked = await client.post(
        "/api/v1/auth/login",
        json={"username": "admin", "password": PASSWORD},
    )
    assert blocked.status_code == 429


async def test_two_factor_is_rate_limited(client):
    for _ in range(10):
        response = await client.post(
            "/api/v1/auth/2fa",
            json={"challenge": "broken", "code": "123456"},
        )
        assert response.status_code == 401
    blocked = await client.post(
        "/api/v1/auth/2fa",
        json={"challenge": "broken", "code": "123456"},
    )
    assert blocked.status_code == 429


async def test_refresh_is_rate_limited(client):
    for _ in range(10):
        response = await client.post(
            "/api/v1/auth/refresh", json={"device_token": "broken"}
        )
        assert response.status_code == 401
    blocked = await client.post(
        "/api/v1/auth/refresh", json={"device_token": "broken"}
    )
    assert blocked.status_code == 429


async def _device_login(
    client: httpx.AsyncClient,
    username: str = "admin",
    password: str = PASSWORD,
) -> tuple[str, int]:
    response = await client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": password, "device_name": "Pixel"},
    )
    assert response.status_code == 200
    data = response.json()
    return data["access_token"], data["device_id"]


async def test_push_token_registration_and_listing(client, session_factory):
    token, device_id = await _device_login(client)
    headers = _auth(token)

    response = await client.post(
        f"/api/v1/devices/{device_id}/push",
        json={"fcm_token": "fcm-token-1"},
        headers=headers,
    )
    assert response.status_code == 200
    assert response.json()["push_enabled"] is True
    assert response.json()["has_push_token"] is True

    async with session_factory() as session:
        device = await session.get(Device, device_id)
        assert device.fcm_token == "fcm-token-1"
        assert device.push_enabled is True
        assert device.push_updated_at is not None

    listing = await client.get("/api/v1/devices", headers=headers)
    item = next(
        entry for entry in listing.json()["items"] if entry["id"] == device_id
    )
    assert item["push_enabled"] is True
    assert item["has_push_token"] is True


async def test_push_token_validation(client):
    token, device_id = await _device_login(client)
    headers = _auth(token)
    empty = await client.post(
        f"/api/v1/devices/{device_id}/push",
        json={"fcm_token": ""},
        headers=headers,
    )
    assert empty.status_code == 422
    too_long = await client.post(
        f"/api/v1/devices/{device_id}/push",
        json={"fcm_token": "x" * 4097},
        headers=headers,
    )
    assert too_long.status_code == 422


async def test_push_toggle_and_clear(client, session_factory):
    token, device_id = await _device_login(client)
    headers = _auth(token)
    await client.post(
        f"/api/v1/devices/{device_id}/push",
        json={"fcm_token": "fcm-token-2"},
        headers=headers,
    )

    disabled = await client.patch(
        f"/api/v1/devices/{device_id}/push",
        json={"enabled": False},
        headers=headers,
    )
    assert disabled.status_code == 200
    assert disabled.json()["push_enabled"] is False
    async with session_factory() as session:
        assert (await session.get(Device, device_id)).push_enabled is False

    cleared = await client.delete(
        f"/api/v1/devices/{device_id}/push", headers=headers
    )
    assert cleared.status_code == 200
    assert cleared.json()["has_push_token"] is False
    async with session_factory() as session:
        assert (await session.get(Device, device_id)).fcm_token is None


async def test_push_registration_keeps_user_disabled_state(
    client, session_factory
):
    token, device_id = await _device_login(client)
    headers = _auth(token)
    first = await client.post(
        f"/api/v1/devices/{device_id}/push",
        json={"fcm_token": "fcm-token-a"},
        headers=headers,
    )
    assert first.json()["push_enabled"] is True
    await client.patch(
        f"/api/v1/devices/{device_id}/push",
        json={"enabled": False},
        headers=headers,
    )

    same = await client.post(
        f"/api/v1/devices/{device_id}/push",
        json={"fcm_token": "fcm-token-a"},
        headers=headers,
    )
    assert same.status_code == 200
    assert same.json()["push_enabled"] is False

    rotated = await client.post(
        f"/api/v1/devices/{device_id}/push",
        json={"fcm_token": "fcm-token-b"},
        headers=headers,
    )
    assert rotated.status_code == 200
    assert rotated.json()["push_enabled"] is False

    async with session_factory() as session:
        device = await session.get(Device, device_id)
        assert device.fcm_token == "fcm-token-b"
        assert device.push_enabled is False


async def test_revoking_device_clears_push_token(client, session_factory):
    token, device_id = await _device_login(client)
    headers = _auth(token)
    await client.post(
        f"/api/v1/devices/{device_id}/push",
        json={"fcm_token": "fcm-token-3"},
        headers=headers,
    )

    revoked = await client.delete(f"/api/v1/devices/{device_id}", headers=headers)
    assert revoked.status_code == 200
    async with session_factory() as session:
        device = await session.get(Device, device_id)
        assert device.revoked_at is not None
        assert device.fcm_token is None

    rejected = await client.post(
        f"/api/v1/devices/{device_id}/push",
        json={"fcm_token": "fcm-token-4"},
        headers=headers,
    )
    assert rejected.status_code == 404


async def test_push_endpoints_are_scoped_to_the_owner(client, session_factory):
    await _add_user(session_factory, "alice", "alice-pass")
    alice_token, alice_device_id = await _device_login(
        client, "alice", "alice-pass"
    )
    admin_token, _ = await _device_login(client)
    admin_headers = _auth(admin_token)
    alice_headers = _auth(alice_token)

    for method, body in (
        ("post", {"fcm_token": "foreign"}),
        ("patch", {"enabled": False}),
        ("delete", None),
    ):
        response = await getattr(client, method)(
            f"/api/v1/devices/{alice_device_id}/push",
            headers=admin_headers,
            **({"json": body} if body is not None else {}),
        )
        assert response.status_code == 404

    assert (
        await client.post(
            f"/api/v1/devices/{alice_device_id}/push",
            json={"fcm_token": "ok"},
            headers=alice_headers,
        )
    ).status_code == 200


async def test_push_token_is_moved_between_devices(client, session_factory):
    admin_token, admin_device_id = await _device_login(client)
    await _add_user(session_factory, "alice", "alice-pass")
    alice_token, alice_device_id = await _device_login(
        client, "alice", "alice-pass"
    )

    assert (
        await client.post(
            f"/api/v1/devices/{admin_device_id}/push",
            json={"fcm_token": "shared-token"},
            headers=_auth(admin_token),
        )
    ).status_code == 200
    assert (
        await client.post(
            f"/api/v1/devices/{alice_device_id}/push",
            json={"fcm_token": "shared-token"},
            headers=_auth(alice_token),
        )
    ).status_code == 200

    async with session_factory() as session:
        admin_device = await session.get(Device, admin_device_id)
        alice_device = await session.get(Device, alice_device_id)
        assert admin_device.fcm_token is None
        assert alice_device.fcm_token == "shared-token"


async def test_refresh_extends_device_expiry(client, session_factory):
    login = await client.post(
        "/api/v1/auth/login",
        json={"username": "admin", "password": PASSWORD},
    )
    data = login.json()
    stale = datetime.now(UTC) - timedelta(days=30)
    async with session_factory() as session:
        device = await session.get(Device, data["device_id"])
        device.expires_at = datetime.now(UTC) + timedelta(days=1)
        device.last_seen_at = stale
        await session.commit()

    before = datetime.now(UTC)
    refreshed = await client.post(
        "/api/v1/auth/refresh", json={"device_token": data["device_token"]}
    )
    assert refreshed.status_code == 200

    async with session_factory() as session:
        device = await session.get(Device, data["device_id"])
        assert device.last_seen_at >= before.replace(tzinfo=None)
        assert device.expires_at >= (before + timedelta(days=80)).replace(tzinfo=None)


async def test_patch_me_theme(client):
    headers = _auth(await _token(client))
    response = await client.patch(
        "/api/v1/me", json={"theme": "paper"}, headers=headers
    )
    assert response.status_code == 200
    profile = response.json()
    assert profile["theme"] == "paper"
    assert profile["username"] == "admin"

    me = await client.get("/api/v1/me", headers=headers)
    assert me.json()["theme"] == "paper"

    invalid = await client.patch(
        "/api/v1/me", json={"theme": "neon"}, headers=headers
    )
    assert invalid.status_code == 422


async def test_admin_status_reports_bot_and_counts(client, monkeypatch):
    headers = _auth(await _token(client))
    await client.post("/api/v1/servers", json=SERVER_PAYLOAD, headers=headers)
    await client.post(
        "/api/v1/subscriptions", json=SUBSCRIPTION_PAYLOAD, headers=headers
    )
    monkeypatch.setattr(
        bot_manager,
        "status",
        lambda: {
            "running": True,
            "connected": True,
            "error": None,
            "token_configured": True,
            "bot_info": {"username": "reminder_bot", "first_name": "Reminder"},
        },
    )

    response = await client.get("/api/v1/admin/status", headers=headers)
    assert response.status_code == 200
    data = response.json()
    assert data["bot"] == {
        "running": True,
        "connected": True,
        "username": "reminder_bot",
        "error": None,
        "enabled": False,
    }
    assert data["counts"] == {
        "users": 1,
        "devices": 1,
        "servers": 1,
        "subscriptions": 1,
    }


async def test_admin_endpoints_require_admin(client, session_factory):
    await _add_user(session_factory, "alice", "alice-pass")
    headers = _auth(await _token(client, "alice", "alice-pass"))
    requests = [
        client.get("/api/v1/admin/status", headers=headers),
        client.get("/api/v1/admin/settings", headers=headers),
        client.patch(
            "/api/v1/admin/settings",
            json={"values": {"morning_time": "08:30"}},
            headers=headers,
        ),
        client.post("/api/v1/admin/bot/start", headers=headers),
        client.post("/api/v1/admin/bot/stop", headers=headers),
    ]
    for request in requests:
        assert (await request).status_code == 403


async def test_admin_settings_hide_proxy_password(client):
    headers = _auth(await _token(client))
    saved = await client.patch(
        "/api/v1/admin/settings",
        json={"values": {"proxy_password": "super-secret-42"}},
        headers=headers,
    )
    assert saved.status_code == 200

    response = await client.get("/api/v1/admin/settings", headers=headers)
    assert response.status_code == 200
    assert "super-secret-42" not in response.text
    items = {item["key"]: item for item in response.json()["items"]}
    assert items["proxy_password"]["value"] == ""
    assert items["proxy_password"]["has_value"] is True
    assert {"key", "description", "type", "value"} <= set(items["morning_time"])


async def test_admin_settings_patch_and_validation(client, session_factory):
    headers = _auth(await _token(client))
    patched = await client.patch(
        "/api/v1/admin/settings",
        json={"values": {"morning_time": "08:30", "morning_enabled": False}},
        headers=headers,
    )
    assert patched.status_code == 200
    items = {item["key"]: item["value"] for item in patched.json()["items"]}
    assert items["morning_time"] == "08:30"
    assert items["morning_enabled"] == "false"

    unknown = await client.patch(
        "/api/v1/admin/settings",
        json={"values": {"no_such_key": "x"}},
        headers=headers,
    )
    assert unknown.status_code == 422

    invalid = await client.patch(
        "/api/v1/admin/settings",
        json={"values": {"morning_time": "99:99"}},
        headers=headers,
    )
    assert invalid.status_code == 422

    async with session_factory() as session:
        assert await settings_svc.morning_time(session) == "08:30"

    assert (
        await client.patch(
            "/api/v1/admin/settings",
            json={"values": {"proxy_password": "saved-secret"}},
            headers=headers,
        )
    ).status_code == 200
    assert (
        await client.patch(
            "/api/v1/admin/settings",
            json={"values": {"proxy_password": ""}},
            headers=headers,
        )
    ).status_code == 200
    async with session_factory() as session:
        assert await settings_svc.proxy_password(session) == "saved-secret"


async def test_admin_bot_start_stop_calls_manager(client, monkeypatch):
    headers = _auth(await _token(client))
    calls: list[str] = []

    async def fake_start() -> bool:
        calls.append("start")
        return True

    async def fake_stop() -> bool:
        calls.append("stop")
        return True

    monkeypatch.setattr(bot_manager, "start", fake_start)
    monkeypatch.setattr(bot_manager, "stop", fake_stop)

    started = await client.post("/api/v1/admin/bot/start", headers=headers)
    assert started.status_code == 200
    assert started.json()["bot"]["enabled"] is True

    stopped = await client.post("/api/v1/admin/bot/stop", headers=headers)
    assert stopped.status_code == 200
    assert stopped.json()["bot"]["enabled"] is False
    assert calls == ["start", "stop"]

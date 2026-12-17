"""FCM delivery tests: payload shape, filtering, retries and token cleanup."""

from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.config import settings
from app.models import Base, Device, User
from app.services import push


@pytest.fixture(autouse=True)
def _fcm_settings(monkeypatch):
    monkeypatch.setattr(settings, "fcm_project_id", "ru-remember-host")
    monkeypatch.setattr(settings, "fcm_credentials_file", "secrets/fake.json")
    push.reset_token_cache()
    yield
    push.reset_token_cache()


@pytest.fixture
async def factory():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield async_sessionmaker(engine, expire_on_commit=False)
    await engine.dispose()


async def _add_user(factory, username: str) -> int:
    async with factory() as session:
        user = User(username=username, password_hash="x", role="user")
        session.add(user)
        await session.commit()
        await session.refresh(user)
        return user.id


async def _add_device(
    factory,
    owner_id: int,
    token: str,
    *,
    push_enabled: bool = True,
    revoked: bool = False,
    expired: bool = False,
) -> int:
    async with factory() as session:
        now = datetime.now(UTC)
        device = Device(
            user_id=owner_id,
            token_hash=f"hash-{token}",
            fcm_token=token,
            push_enabled=push_enabled,
            created_at=now,
            last_seen_at=now,
            expires_at=now + (timedelta(days=-1) if expired else timedelta(days=30)),
            revoked_at=now if revoked else None,
        )
        session.add(device)
        await session.commit()
        await session.refresh(device)
        return device.id


def _response(status: int, body: dict | None = None) -> httpx.Response:
    return httpx.Response(status, json=body or {})


class _FakeCredentials:
    def __init__(self, token: str, expiry: datetime) -> None:
        self.valid = False
        self.token = token
        self.expiry = expiry
        self.refresh_calls = 0
        self.last_request = None

    def refresh(self, request) -> None:
        self.refresh_calls += 1
        self.last_request = request


async def test_access_token_is_cached_between_sends(monkeypatch):
    credentials = _FakeCredentials(
        "fresh-token", datetime.now(UTC) + timedelta(hours=1)
    )
    monkeypatch.setattr(push, "_load_credentials", lambda: credentials)

    first = await push._get_access_token()
    second = await push._get_access_token()

    assert first == second == "fresh-token"
    assert credentials.refresh_calls == 1
    assert credentials.last_request is not None


async def test_token_is_refreshed_when_expiry_is_near(monkeypatch):
    credentials = _FakeCredentials(
        "stale-token", datetime.now(UTC) + timedelta(seconds=30)
    )
    # Credentials may still report valid while the cached expiry is stale.
    credentials.valid = True
    monkeypatch.setattr(push, "_load_credentials", lambda: credentials)

    token = await push._get_access_token()

    assert token == "stale-token"
    assert credentials.refresh_calls == 1


def test_build_message_is_data_only_with_string_data():
    message = push.build_message(
        "token",
        "Title",
        "Body",
        {"reminder_id": 7, "type": "reminder"},
    )
    assert message["token"] == "token"
    assert "notification" not in message
    assert "notification" not in message["android"]
    assert message["android"] == {"priority": "high"}
    assert message["data"]["title"] == "Title"
    assert message["data"]["body"] == "Body"
    assert message["data"]["reminder_id"] == "7"
    assert message["data"]["type"] == "reminder"


def test_build_message_overrides_title_and_body_from_data():
    message = push.build_message(
        "token",
        "Title",
        "Body",
        {"title": "Old", "body": "Old body", "type": "digest"},
    )
    assert message["data"] == {
        "title": "Title",
        "body": "Body",
        "type": "digest",
    }


async def test_send_push_filters_devices_and_payload(factory, monkeypatch):
    owner = await _add_user(factory, "admin")
    other = await _add_user(factory, "alice")
    first = await _add_device(factory, owner, "first")
    await _add_device(factory, owner, "second")
    await _add_device(factory, owner, "disabled", push_enabled=False)
    await _add_device(factory, owner, "revoked", revoked=True)
    await _add_device(factory, owner, "expired", expired=True)
    await _add_device(factory, other, "foreign")

    calls: list[tuple[str, str, dict]] = []

    async def fake_token() -> str:
        return "access"

    async def fake_post(client, url, access_token, message):
        calls.append((url, access_token, message))
        return _response(200, {"name": "ok"})

    monkeypatch.setattr(push, "_get_access_token", fake_token)
    monkeypatch.setattr(push, "_post", fake_post)

    async with factory() as session:
        sent = await push.send_reminder_push(
            session, owner, "Title", "Body", {"reminder_id": first}
        )

    assert sent == 2
    tokens = {message["token"] for _, _, message in calls}
    assert tokens == {"first", "second"}
    assert all("ru-remember-host" in url for url, _, _ in calls)
    message = calls[0][2]
    assert "notification" not in message
    assert message["data"]["title"] == "Title"
    assert message["data"]["body"] == "Body"
    assert message["data"]["reminder_id"] == str(first)


async def test_unregistered_token_is_cleared(factory, monkeypatch):
    owner = await _add_user(factory, "admin")
    device_id = await _add_device(factory, owner, "gone")

    async def fake_token() -> str:
        return "access"

    async def fake_post(client, url, access_token, message):
        return _response(
            404,
            {
                "error": {
                    "status": "NOT_FOUND",
                    "details": [{"errorCode": "UNREGISTERED"}],
                }
            },
        )

    monkeypatch.setattr(push, "_get_access_token", fake_token)
    monkeypatch.setattr(push, "_post", fake_post)

    async with factory() as session:
        sent = await push.send_reminder_push(session, owner, "Title", "Body")
        device = await session.get(Device, device_id)
        assert sent == 0
        assert device.fcm_token is None
        assert device.push_updated_at is not None


@pytest.mark.parametrize("code", ["SENDER_ID_MISMATCH", "REGISTRATION_TOKEN_NOT_REGISTERED"])
async def test_other_unregistered_codes_clear_token(factory, monkeypatch, code):
    owner = await _add_user(factory, "admin")
    device_id = await _add_device(factory, owner, "gone")

    async def fake_token() -> str:
        return "access"

    async def fake_post(client, url, access_token, message):
        return _response(
            404,
            {"error": {"status": "NOT_FOUND", "details": [{"errorCode": code}]}},
        )

    monkeypatch.setattr(push, "_get_access_token", fake_token)
    monkeypatch.setattr(push, "_post", fake_post)

    async with factory() as session:
        await push.send_reminder_push(session, owner, "Title", "Body")
        device = await session.get(Device, device_id)
        assert device.fcm_token is None


async def test_server_errors_are_retried(factory, monkeypatch):
    owner = await _add_user(factory, "admin")
    await _add_device(factory, owner, "flaky")
    responses = [
        _response(500),
        _response(503),
        _response(200, {"name": "ok"}),
    ]
    calls = 0

    async def fake_token() -> str:
        return "access"

    async def fake_post(client, url, access_token, message):
        nonlocal calls
        response = responses[calls]
        calls += 1
        return response

    async def no_sleep(delay: float) -> None:
        return None

    monkeypatch.setattr(push, "_get_access_token", fake_token)
    monkeypatch.setattr(push, "_post", fake_post)
    monkeypatch.setattr(push, "_sleep", no_sleep)

    async with factory() as session:
        sent = await push.send_reminder_push(session, owner, "Title", "Body")

    assert sent == 1
    assert calls == 3


async def test_rate_limit_is_retried(factory, monkeypatch):
    owner = await _add_user(factory, "admin")
    await _add_device(factory, owner, "limited")
    responses = [_response(429), _response(200, {"name": "ok"})]
    calls = 0

    async def fake_token() -> str:
        return "access"

    async def fake_post(client, url, access_token, message):
        nonlocal calls
        response = responses[calls]
        calls += 1
        return response

    async def no_sleep(delay: float) -> None:
        return None

    monkeypatch.setattr(push, "_get_access_token", fake_token)
    monkeypatch.setattr(push, "_post", fake_post)
    monkeypatch.setattr(push, "_sleep", no_sleep)

    async with factory() as session:
        sent = await push.send_reminder_push(session, owner, "Title", "Body")

    assert sent == 1
    assert calls == 2


@pytest.mark.parametrize("status", [401, 403])
async def test_auth_error_refreshes_token_and_retries(
    factory, monkeypatch, status
):
    owner = await _add_user(factory, "admin")
    await _add_device(factory, owner, "auth")
    tokens: list[str] = []

    async def fake_token() -> str:
        return "old-token"

    async def fake_refresh() -> str:
        return "new-token"

    async def fake_post(client, url, access_token, message):
        tokens.append(access_token)
        if len(tokens) == 1:
            return _response(status)
        return _response(200, {"name": "ok"})

    monkeypatch.setattr(push, "_get_access_token", fake_token)
    monkeypatch.setattr(push, "_refresh_access_token", fake_refresh)
    monkeypatch.setattr(push, "_post", fake_post)

    async with factory() as session:
        sent = await push.send_reminder_push(session, owner, "Title", "Body")

    assert sent == 1
    assert tokens == ["old-token", "new-token"]


async def test_push_is_off_without_credentials(factory, monkeypatch):
    monkeypatch.setattr(settings, "fcm_project_id", "")
    monkeypatch.setattr(settings, "fcm_credentials_file", "")
    owner = await _add_user(factory, "admin")
    await _add_device(factory, owner, "token")

    called = False

    async def fake_post(client, url, access_token, message):
        nonlocal called
        called = True
        return _response(200)

    monkeypatch.setattr(push, "_post", fake_post)

    async with factory() as session:
        assert await push.send_reminder_push(session, owner, "Title", "Body") == 0
        assert await push.owners_with_push(session) == set()
    assert called is False

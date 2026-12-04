import time
from types import SimpleNamespace

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.auth import PENDING_2FA_COOKIE, SESSION_COOKIE, ensure_admin_user
from app.config import settings
from app.db import get_session
from app.factory import create_app
from app.models import Base, User
from app.routers.web import totp_limiter
from app.security import hash_password
from app.services import twofactor
from tools.totp.totp import code_at

PASSWORD = "secret-pass"


def _step() -> int:
    return int(time.time() // 30)


def _invalid_code(secret: str) -> str:
    """Return a 6-digit code that is not valid in the nearby time window."""
    valid = {code_at(secret, _step() + offset) for offset in range(-1, 6)}
    return next(f"{value:06d}" for value in range(1_000_000) if f"{value:06d}" not in valid)


@pytest.fixture(autouse=True)
def _isolate_storage(monkeypatch, tmp_path):
    """Keep TOTP files inside the test and reset the code limiter."""
    monkeypatch.setattr(settings, "database_path", str(tmp_path / "remember.db"))
    totp_limiter.reset()
    yield
    totp_limiter.reset()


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
async def app(engine, session_factory, monkeypatch):
    monkeypatch.setattr(settings, "admin_password", PASSWORD)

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


async def _login(client: httpx.AsyncClient, username: str = "admin", password: str = PASSWORD):
    return await client.post(
        "/login", data={"username": username, "password": password}
    )


async def _enable_2fa(session_factory, username: str = "admin") -> tuple[int, str, int]:
    async with session_factory() as session:
        user = await session.scalar(select(User).where(User.username == username))
        assert user is not None
        setup = twofactor.begin_setup(user)
        step = _step()
        assert twofactor.confirm_setup(user.id, code_at(setup["secret"], step))
        return user.id, setup["secret"], step


async def test_service_setup_confirm_verify_replay():
    user = SimpleNamespace(id=1, username="alice")
    setup = twofactor.begin_setup(user)

    assert twofactor.pending_setup(1) is not None
    assert twofactor.pending_setup(1)["secret"] == setup["secret"]
    assert not twofactor.enabled(1)

    step = _step()
    assert twofactor.confirm_setup(1, code_at(setup["secret"], step))
    assert twofactor.enabled(1)
    assert twofactor.pending_setup(1) is None

    with pytest.raises(ValueError):
        twofactor.begin_setup(user)

    assert not twofactor.verify(1, code_at(setup["secret"], step))
    assert twofactor.verify(1, code_at(setup["secret"], step + 1))


async def test_service_disable_needs_unused_code_and_clears_pending():
    setup = twofactor.begin_setup(SimpleNamespace(id=4, username="dave"))
    step = _step()
    assert twofactor.confirm_setup(4, code_at(setup["secret"], step))

    twofactor.pending_store(4).save(
        {"secret": setup["secret"], "uri": setup["uri"], "created": time.time()}
    )
    assert not twofactor.disable(4, code_at(setup["secret"], step))
    assert twofactor.disable(4, code_at(setup["secret"], step + 1))
    assert not twofactor.enabled(4)
    assert not twofactor.pending_path(4).exists()


async def test_service_pending_setup_expires():
    setup = twofactor.begin_setup(SimpleNamespace(id=2, username="bob"))
    pending = twofactor.pending_setup(2)
    assert pending is not None

    pending["created"] = time.time() - 10_000
    twofactor.pending_store(2).save(pending)

    assert not twofactor.confirm_setup(2, code_at(setup["secret"], _step()))
    assert not twofactor.enabled(2)


async def test_service_reset_removes_active_and_pending_files():
    setup = twofactor.begin_setup(SimpleNamespace(id=3, username="carol"))
    assert twofactor.pending_path(3).exists()

    assert twofactor.confirm_setup(3, code_at(setup["secret"], _step()))
    assert twofactor.active_path(3).exists()

    twofactor.pending_store(3).save(
        {"secret": setup["secret"], "uri": setup["uri"], "created": time.time()}
    )
    assert twofactor.pending_path(3).exists()

    twofactor.reset(3)
    assert not twofactor.active_path(3).exists()
    assert not twofactor.pending_path(3).exists()
    twofactor.reset(3)


async def test_qr_png_returns_png_bytes():
    png = twofactor.qr_png("otpauth://totp/Remember:alice?secret=ABC")
    assert png.startswith(b"\x89PNG")


async def test_login_requires_totp_code(client, session_factory):
    _, secret, step = await _enable_2fa(session_factory)

    login = await _login(client)
    assert login.status_code == 303
    assert login.headers["location"] == "/login/2fa"
    assert client.cookies.get(PENDING_2FA_COOKIE) is not None
    assert client.cookies.get(SESSION_COOKIE) is None

    page = await client.get("/login/2fa")
    assert page.status_code == 200

    bad = await client.post("/login/2fa", data={"code": _invalid_code(secret)})
    assert bad.status_code == 303
    assert "/login/2fa?error=" in bad.headers["location"]
    assert client.cookies.get(PENDING_2FA_COOKIE) is not None
    assert client.cookies.get(SESSION_COOKIE) is None

    good = await client.post(
        "/login/2fa", data={"code": code_at(secret, step + 1)}
    )
    assert good.status_code == 303
    assert good.headers["location"] == "/"
    assert client.cookies.get(PENDING_2FA_COOKIE) is None
    assert client.cookies.get(SESSION_COOKIE) is not None

    assert (await client.get("/")).status_code == 200


async def test_pending_cookie_does_not_authenticate(client, session_factory):
    await _enable_2fa(session_factory)
    await _login(client)
    assert client.cookies.get(PENDING_2FA_COOKIE) is not None

    response = await client.get("/")
    assert response.status_code == 303
    assert response.headers["location"] == "/login"


async def test_login_2fa_without_pending_cookie_redirects(client):
    response = await client.get("/login/2fa")
    assert response.status_code == 303
    assert "/login?error=" in response.headers["location"]


async def test_twofactor_settings_flow(client, session_factory):
    await _login(client)
    async with session_factory() as session:
        admin = await session.scalar(select(User).where(User.username == "admin"))
        assert admin is not None
        admin_id = admin.id
        epoch = admin.session_epoch

    start = await client.post("/settings/2fa/setup")
    assert start.status_code == 303
    assert start.headers["location"] == "/settings/2fa"

    pending = twofactor.pending_setup(admin_id)
    assert pending is not None
    secret = pending["secret"]

    page = await client.get("/settings/2fa")
    assert page.status_code == 200
    assert secret in page.text
    assert "/settings/2fa/qr" in page.text

    qr = await client.get("/settings/2fa/qr")
    assert qr.status_code == 200
    assert qr.headers["content-type"].startswith("image/png")
    assert qr.content.startswith(b"\x89PNG")

    step = _step()
    enable = await client.post(
        "/settings/2fa/enable", data={"code": code_at(secret, step)}
    )
    assert enable.status_code == 303
    assert enable.headers["location"].startswith("/settings?msg=")
    async with session_factory() as session:
        admin = await session.get(User, admin_id)
        assert admin is not None
        assert twofactor.enabled(admin_id)
        assert admin.session_epoch == epoch + 1

    status = await client.get("/settings/2fa")
    assert status.status_code == 200
    assert "2FA включена" in status.text

    disable = await client.post(
        "/settings/2fa/disable", data={"code": code_at(secret, step + 1)}
    )
    assert disable.status_code == 303
    assert disable.headers["location"].startswith("/settings?msg=")
    async with session_factory() as session:
        admin = await session.get(User, admin_id)
        assert admin is not None
        assert not twofactor.enabled(admin_id)
        assert admin.session_epoch == epoch + 2


async def test_admin_resets_other_user_twofactor(client, session_factory):
    async with session_factory() as session:
        target = User(
            username="second",
            password_hash=hash_password("second-pass"),
            role="user",
            is_active=True,
        )
        session.add(target)
        await session.commit()
        await session.refresh(target)
        target_id = target.id
        epoch = target.session_epoch

    await _enable_2fa(session_factory, "second")
    assert twofactor.enabled(target_id)

    await _login(client)
    response = await client.post(f"/users/{target_id}/2fa/reset")
    assert response.status_code == 303
    assert "/users?msg=" in response.headers["location"]

    assert not twofactor.enabled(target_id)
    assert not twofactor.active_path(target_id).exists()
    assert not twofactor.pending_path(target_id).exists()
    async with session_factory() as session:
        target = await session.get(User, target_id)
        assert target is not None
        assert target.session_epoch == epoch + 1


async def test_admin_can_reset_own_twofactor_without_losing_session(
    client, session_factory
):
    admin_id, secret, step = await _enable_2fa(session_factory)

    await _login(client)
    verified = await client.post(
        "/login/2fa", data={"code": code_at(secret, step + 1)}
    )
    assert verified.status_code == 303
    assert client.cookies.get(SESSION_COOKIE) is not None

    response = await client.post(f"/users/{admin_id}/2fa/reset")
    assert response.status_code == 303
    assert "/users?msg=" in response.headers["location"]
    assert not twofactor.enabled(admin_id)

    # The epoch was bumped, but the admin received a fresh session cookie.
    assert (await client.get("/settings")).status_code == 200


async def test_login_2fa_rate_limit(client, session_factory):
    _, secret, _ = await _enable_2fa(session_factory)
    await _login(client)
    assert client.cookies.get(PENDING_2FA_COOKIE) is not None

    totp_limiter.reset()
    bad_code = _invalid_code(secret)
    for _ in range(10):
        response = await client.post("/login/2fa", data={"code": bad_code})
        assert response.status_code == 303

    blocked = await client.post("/login/2fa", data={"code": bad_code})
    assert blocked.status_code == 429

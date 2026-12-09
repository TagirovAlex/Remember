"""Scheduled digests always reach push and only optionally reach Telegram."""

from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.bot.sender import (
    send_digest_to_subscribers,
    send_evening_reminder_to_subscribers,
)
from app.models import Base, BotSubscriber, Device, Server, User
from app.services.reminder_delivery import (
    MORNING_EVENT,
    clear_telegram_sender,
    deliver_digest,
    deliver_evening,
    set_telegram_sender,
)


class _FakeBot:
    def __init__(self) -> None:
        self.messages: list[tuple[int, str]] = []

    async def send_message(self, chat_id: int, text: str, **kwargs) -> None:
        self.messages.append((chat_id, text))


class _PushRecorder:
    def __init__(self) -> None:
        self.calls: list[tuple[int, str, str, dict]] = []

    async def __call__(self, session, owner_id, title, body, data) -> int:
        self.calls.append((owner_id, title, body, data))
        return 1


@pytest.fixture(autouse=True)
def _isolate_telegram_channel():
    clear_telegram_sender()
    yield
    clear_telegram_sender()


@pytest.fixture
async def factory():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield async_sessionmaker(engine, expire_on_commit=False)
    await engine.dispose()


async def _add_user(
    factory,
    *,
    subscribed: bool,
    username: str = "admin",
    telegram_id: int = 12345,
) -> User:
    async with factory() as session:
        user = User(
            username=username,
            password_hash="x",
            role="admin",
            telegram_id=telegram_id,
            telegram_id_confirmed=True,
        )
        session.add(user)
        await session.commit()
        await session.refresh(user)
        if subscribed:
            session.add(
                BotSubscriber(chat_id=555, user_id=user.id, is_active=True)
            )
            await session.commit()
        return user


async def _add_device(factory, owner_id: int, token: str = "device-token") -> None:
    async with factory() as session:
        now = datetime.now(UTC)
        session.add(
            Device(
                user_id=owner_id,
                token_hash=f"hash-{token}",
                fcm_token=token,
                push_enabled=True,
                created_at=now,
                last_seen_at=now,
                expires_at=now + timedelta(days=30),
            )
        )
        await session.commit()


async def _add_overdue_server(factory, owner_id: int) -> None:
    async with factory() as session:
        session.add(
            Server(
                name="gpu-overdue",
                kind="gpu",
                provider="Hetzner",
                amount_rub=1000,
                period="monthly",
                next_due=date(2020, 1, 1),
                is_active=True,
                owner_id=owner_id,
            )
        )
        await session.commit()


@pytest.fixture(autouse=True)
def _push_configured(monkeypatch):
    monkeypatch.setattr("app.services.push.configured", lambda: True)


async def test_digest_reaches_push_and_telegram(factory, monkeypatch):
    user = await _add_user(factory, subscribed=True)
    await _add_device(factory, user.id)
    push = _PushRecorder()
    monkeypatch.setattr("app.services.push.send_push", push)
    bot = _FakeBot()

    sent = await send_digest_to_subscribers(bot, factory)

    assert sent == 2
    assert len(push.calls) == 1
    assert push.calls[0][0] == user.id
    assert push.calls[0][3]["type"] == "digest"
    assert len(bot.messages) == 1
    assert bot.messages[0][0] == 555


async def test_digest_reaches_push_without_telegram(factory, monkeypatch):
    user = await _add_user(factory, subscribed=False)
    await _add_device(factory, user.id)
    push = _PushRecorder()
    monkeypatch.setattr("app.services.push.send_push", push)

    sent = await deliver_digest(factory)

    assert sent == 1
    assert len(push.calls) == 1
    assert push.calls[0][0] == user.id


async def test_digest_reaches_telegram_without_devices(factory):
    await _add_user(factory, subscribed=True)
    bot = _FakeBot()

    sent = await send_digest_to_subscribers(bot, factory)

    assert sent == 1
    assert len(bot.messages) == 1


async def test_evening_reaches_push_and_telegram(factory, monkeypatch):
    user = await _add_user(factory, subscribed=True)
    await _add_device(factory, user.id)
    await _add_overdue_server(factory, user.id)
    push = _PushRecorder()
    monkeypatch.setattr("app.services.push.send_push", push)
    bot = _FakeBot()

    sent = await send_evening_reminder_to_subscribers(bot, factory)

    assert sent == 2
    assert len(push.calls) == 1
    assert push.calls[0][3]["type"] == "overdue"
    assert "gpu-overdue" in push.calls[0][2]
    assert len(bot.messages) == 1
    assert "gpu-overdue" in bot.messages[0][1]


async def test_evening_reaches_push_without_telegram(factory, monkeypatch):
    user = await _add_user(factory, subscribed=False)
    await _add_device(factory, user.id)
    await _add_overdue_server(factory, user.id)
    push = _PushRecorder()
    monkeypatch.setattr("app.services.push.send_push", push)

    sent = await deliver_evening(factory)

    assert sent == 1
    assert len(push.calls) == 1


async def test_evening_skips_users_without_overdue(factory):
    await _add_user(factory, subscribed=True)
    bot = _FakeBot()

    sent = await send_evening_reminder_to_subscribers(bot, factory)

    assert sent == 0
    assert bot.messages == []


async def test_push_only_and_telegram_only_users_get_one_copy(
    factory, monkeypatch
):
    push_user = await _add_user(factory, subscribed=False, username="push")
    telegram_user = await _add_user(
        factory, subscribed=True, username="telegram", telegram_id=67890
    )
    await _add_device(factory, push_user.id)
    push_calls: list[int] = []
    telegram_calls: list[int] = []

    async def fake_push(session, owner_id, title, body, data) -> int:
        if owner_id == push_user.id:
            push_calls.append(owner_id)
            return 1
        return 0

    async def fake_telegram(session, owner_id, text, digest) -> int:
        if owner_id == telegram_user.id:
            telegram_calls.append(owner_id)
            return 1
        return 0

    monkeypatch.setattr("app.services.push.send_push", fake_push)
    set_telegram_sender(MORNING_EVENT, fake_telegram)

    sent = await deliver_digest(factory)

    assert sent == 2
    assert push_calls == [push_user.id]
    assert telegram_calls == [telegram_user.id]

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.bot.sender import send_due_reminders
from app.models import Base, BotSubscriber, Device, Reminder, User
from app.services.reminder_delivery import (
    REMINDER_EVENT,
    clear_telegram_sender,
    deliver_due,
    render_reminder_text,
    set_telegram_sender,
)
from app.services.reminders import ensure_utc


class _FakeBot:
    def __init__(self) -> None:
        self.messages: list[tuple[int, str]] = []

    async def send_message(self, chat_id: int, text: str, **kwargs) -> None:
        self.messages.append((chat_id, text))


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


async def _add_admin(factory, *, subscribed: bool = True) -> User:
    async with factory() as session:
        user = User(
            username="admin",
            password_hash="x",
            role="admin",
            telegram_id=12345,
            telegram_id_confirmed=True,
        )
        session.add(user)
        await session.commit()
        await session.refresh(user)
        if subscribed:
            session.add(
                BotSubscriber(chat_id=555, user_id=user.id, name="admin", is_active=True)
            )
            await session.commit()
        return user


async def _add_reminder(factory, owner_id: int, *, recurrence: str = "daily") -> int:
    async with factory() as session:
        now = datetime.now(UTC)
        reminder = Reminder(
            owner_id=owner_id,
            title="Проверить бэкап",
            notes="не забыть",
            start_at=now - timedelta(days=1),
            next_at=now - timedelta(minutes=1),
            recurrence=recurrence,
        )
        session.add(reminder)
        await session.commit()
        return reminder.id


async def _next_at(factory, reminder_id: int) -> datetime:
    async with factory() as session:
        reminder = await session.get(Reminder, reminder_id)
        return ensure_utc(reminder.next_at)


async def _add_device(factory, owner_id: int) -> None:
    async with factory() as session:
        now = datetime.now(UTC)
        session.add(
            Device(
                user_id=owner_id,
                token_hash="push-device",
                fcm_token="push-token",
                push_enabled=True,
                created_at=now,
                last_seen_at=now,
                expires_at=now + timedelta(days=30),
            )
        )
        await session.commit()


class _PushRecorder:
    def __init__(self) -> None:
        self.calls: list[tuple[int, str, str, dict]] = []

    async def __call__(self, session, owner_id, title, body, data) -> int:
        self.calls.append((owner_id, title, body, data))
        return 1


async def test_send_due_reminder_and_advance_next(factory):
    user = await _add_admin(factory)
    reminder_id = await _add_reminder(factory, user.id)
    bot = _FakeBot()

    sent = await send_due_reminders(bot, factory=factory)

    assert sent == 1
    assert bot.messages and bot.messages[0][0] == 555
    assert "Проверить бэкап" in bot.messages[0][1]
    async with factory() as session:
        reminder = await session.get(Reminder, reminder_id)
        assert reminder.is_active is True
        assert reminder.last_sent_at is not None
        assert ensure_utc(reminder.next_at) > datetime.now(UTC)


async def test_send_once_deactivates(factory):
    user = await _add_admin(factory)
    reminder_id = await _add_reminder(factory, user.id, recurrence="once")
    bot = _FakeBot()

    sent = await send_due_reminders(bot, factory=factory)

    assert sent == 1
    async with factory() as session:
        reminder = await session.get(Reminder, reminder_id)
        assert reminder.is_active is False


async def test_send_without_subscriber_does_not_fail(factory):
    user = await _add_admin(factory, subscribed=False)
    await _add_reminder(factory, user.id)
    bot = _FakeBot()

    sent = await send_due_reminders(bot, factory=factory)

    assert sent == 0
    assert bot.messages == []


async def test_push_and_telegram_advance_next_once(factory, monkeypatch):
    user = await _add_admin(factory)
    reminder_id = await _add_reminder(factory, user.id)
    old_next = await _next_at(factory, reminder_id)
    push = _PushRecorder()
    monkeypatch.setattr("app.services.push.send_reminder_push", push)
    bot = _FakeBot()

    sent = await send_due_reminders(bot, factory=factory)

    assert sent == 2
    assert len(push.calls) == 1
    assert push.calls[0][0] == user.id
    assert push.calls[0][1] == "Напоминание"
    assert push.calls[0][3]["type"] == "reminder"
    assert len(bot.messages) == 1
    new_next = await _next_at(factory, reminder_id)
    assert new_next - old_next == timedelta(days=1)


async def test_push_only_without_bot(factory, monkeypatch):
    user = await _add_admin(factory, subscribed=False)
    await _add_reminder(factory, user.id)
    push = _PushRecorder()
    monkeypatch.setattr("app.services.push.send_reminder_push", push)

    sent = await deliver_due(factory)

    assert sent == 1
    assert len(push.calls) == 1
    assert push.calls[0][0] == user.id


async def test_telegram_only_without_devices(factory):
    user = await _add_admin(factory)
    await _add_reminder(factory, user.id)
    bot = _FakeBot()

    sent = await send_due_reminders(bot, factory=factory)

    assert sent == 1
    assert len(bot.messages) == 1


async def test_registered_telegram_channel_is_used(factory):
    user = await _add_admin(factory, subscribed=False)
    await _add_reminder(factory, user.id)
    calls: list[int] = []

    async def sender(session, reminder, text) -> int:
        calls.append(reminder.id)
        return 1

    set_telegram_sender(REMINDER_EVENT, sender)
    sent = await deliver_due(factory)

    assert sent == 1
    assert len(calls) == 1


async def test_second_run_in_same_minute_does_not_resend(factory, monkeypatch):
    user = await _add_admin(factory)
    reminder_id = await _add_reminder(factory, user.id)
    push = _PushRecorder()
    monkeypatch.setattr("app.services.push.send_reminder_push", push)
    bot = _FakeBot()

    first = await send_due_reminders(bot, factory=factory)
    second = await send_due_reminders(bot, factory=factory)

    assert first == 2
    assert second == 0
    assert len(push.calls) == 1
    assert len(bot.messages) == 1
    async with factory() as session:
        reminder = await session.get(Reminder, reminder_id)
        assert reminder.is_active is True


async def test_zero_delivery_keeps_reminder_due_then_retries(
    factory, monkeypatch
):
    user = await _add_admin(factory, subscribed=False)
    reminder_id = await _add_reminder(factory, user.id)
    old_next = await _next_at(factory, reminder_id)
    await _add_device(factory, user.id)
    monkeypatch.setattr("app.services.push.enabled", lambda: True)
    responses = [0, 1]

    async def fake_push(session, owner_id, title, body, data) -> int:
        return responses.pop(0)

    monkeypatch.setattr("app.services.push.send_reminder_push", fake_push)

    first = await deliver_due(factory)
    async with factory() as session:
        reminder = await session.get(Reminder, reminder_id)
        assert first == 0
        assert reminder.last_sent_at is None
        assert ensure_utc(reminder.next_at) == old_next

    second = await deliver_due(factory)
    async with factory() as session:
        reminder = await session.get(Reminder, reminder_id)
        assert second == 1
        assert reminder.last_sent_at is not None
        assert ensure_utc(reminder.next_at) - old_next == timedelta(days=1)


async def test_no_targets_still_advances_reminder(factory, monkeypatch):
    user = await _add_admin(factory, subscribed=False)
    reminder_id = await _add_reminder(factory, user.id)
    old_next = await _next_at(factory, reminder_id)

    sent = await deliver_due(factory)

    async with factory() as session:
        reminder = await session.get(Reminder, reminder_id)
        assert sent == 0
        assert reminder.last_sent_at is not None
        assert ensure_utc(reminder.next_at) - old_next == timedelta(days=1)


def test_render_reminder_text_contains_schedule_and_time():
    now = datetime(2026, 9, 15, 12, 0, tzinfo=UTC)
    reminder = Reminder(
        owner_id=1,
        title="Оплатить сервер",
        notes="карта",
        start_at=now,
        next_at=now,
        recurrence="monthly",
        month_day=15,
    )
    text = render_reminder_text(reminder, "UTC")
    assert text.startswith("Напоминание\n\nОплатить сервер\nкарта\n\n")
    assert "15-го числа" in text
    assert "15.09.2026 12:00" in text

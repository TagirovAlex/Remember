from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.bot.sender import render_reminder_text, send_due_reminders
from app.models import Base, BotSubscriber, Reminder, User
from app.services.reminders import ensure_utc


class _FakeBot:
    def __init__(self) -> None:
        self.messages: list[tuple[int, str]] = []

    async def send_message(self, chat_id: int, text: str, **kwargs) -> None:
        self.messages.append((chat_id, text))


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

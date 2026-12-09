"""Telegram channel for scheduled events and compatibility entry points.

Delivery itself lives in :mod:`app.services.reminder_delivery`, so push works
with or without the bot. This module only turns dispatcher events into Telegram
messages (with their inline keyboards) and keeps the public wrappers used by the
existing tests.
"""

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.bot.keyboards import digest_pay_keyboard, pay_keyboard
from app.models import BotSubscriber, Reminder
from app.services.reminder_delivery import (
    EVENING_EVENT,
    MORNING_EVENT,
    REMINDER_EVENT,
    TelegramSender,
    bound_subscribers,
    clear_telegram_sender,
    deliver_digest,
    deliver_due,
    deliver_evening,
    set_telegram_sender,
)


async def _send_to_chats(
    bot: Bot,
    subscribers: list[BotSubscriber],
    text: str,
    keyboard=None,
) -> int:
    """Send ``text`` to every chat, skipping chats that reject the message."""
    sent = 0
    for subscriber in subscribers:
        try:
            await bot.send_message(
                chat_id=subscriber.chat_id, text=text, reply_markup=keyboard
            )
            sent += 1
        except TelegramAPIError:
            continue
    return sent


async def _user_chats(session: AsyncSession, user_id: int) -> list[BotSubscriber]:
    subscribers = await bound_subscribers(session)
    return [
        subscriber
        for subscriber in subscribers
        if subscriber.user_id == user_id
    ]


def make_digest_sender(bot: Bot) -> TelegramSender:
    """Build the Telegram channel callable for the morning digest."""

    async def send(
        session: AsyncSession, owner_id: int, text: str, digest: dict
    ) -> int:
        chats = await _user_chats(session, owner_id)
        return await _send_to_chats(
            bot, chats, text, digest_pay_keyboard(digest)
        )

    return send


def make_evening_sender(bot: Bot) -> TelegramSender:
    """Build the Telegram channel callable for the evening overdue notice."""

    async def send(
        session: AsyncSession, owner_id: int, text: str, digest: dict
    ) -> int:
        chats = await _user_chats(session, owner_id)
        return await _send_to_chats(
            bot, chats, text, pay_keyboard(digest["overdue"])
        )

    return send


def make_reminder_sender(bot: Bot) -> TelegramSender:
    """Build the Telegram channel callable for due reminders."""

    async def send(
        session: AsyncSession, reminder: Reminder, text: str
    ) -> int:
        chats = await _user_chats(session, reminder.owner_id)
        return await _send_to_chats(bot, chats, text)

    return send


def register_telegram_channel(bot: Bot) -> None:
    """Register all Telegram event channels for a running bot."""
    set_telegram_sender(MORNING_EVENT, make_digest_sender(bot))
    set_telegram_sender(EVENING_EVENT, make_evening_sender(bot))
    set_telegram_sender(REMINDER_EVENT, make_reminder_sender(bot))


def unregister_telegram_channel() -> None:
    """Drop every Telegram event channel (the bot is stopping)."""
    clear_telegram_sender()


async def send_digest_to_subscribers(
    bot: Bot, factory: async_sessionmaker[AsyncSession] | None = None
) -> int:
    """Send the morning digest through the shared dispatcher."""
    return await deliver_digest(
        factory, telegram_sender=make_digest_sender(bot)
    )


async def send_evening_reminder_to_subscribers(
    bot: Bot, factory: async_sessionmaker[AsyncSession] | None = None
) -> int:
    """Send the evening overdue notice through the shared dispatcher."""
    return await deliver_evening(
        factory, telegram_sender=make_evening_sender(bot)
    )


async def send_due_reminders(
    bot: Bot, factory: async_sessionmaker[AsyncSession] | None = None
) -> int:
    """Deliver due reminders through the shared dispatcher."""
    return await deliver_due(
        factory, telegram_sender=make_reminder_sender(bot)
    )

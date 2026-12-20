"""Unified delivery of scheduled events to push and Telegram channels.

Every dispatcher computes its event (digest entries, overdue list or due
reminders) once, sends it to FCM devices and to the optional Telegram channel,
and only then updates stored state. Telegram channel callables are registered by
the bot manager; without them push delivery keeps working.

The module keeps the public wrappers used by the bot tests
(``send_digest_to_subscribers``, ``send_evening_reminder_to_subscribers`` and
``send_due_reminders`` live in ``app.bot.sender``).
"""

import logging
from collections.abc import Awaitable, Callable
from datetime import UTC, date, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db import SessionLocal
from app.models import BotSubscriber, Reminder, User
from app.services import push, reminders
from app.services import settings as settings_service
from app.services.billing import collect_digest
from app.services.notify import fmt_money, render_digest
from app.services.settings import remind_soon_days

logger = logging.getLogger(__name__)

MORNING_EVENT = "morning"
EVENING_EVENT = "evening"
REMINDER_EVENT = "reminder"

TelegramSender = Callable[..., Awaitable[int]]
_telegram_senders: dict[str, TelegramSender] = {}


def set_telegram_sender(
    event: str | TelegramSender, sender: TelegramSender | None = None
) -> None:
    """Register the Telegram channel callable for one scheduled event.

    ``set_telegram_sender(callable)`` is kept as a shorthand for the reminder
    event from the earlier single-event API.
    """
    if sender is None:
        _telegram_senders[REMINDER_EVENT] = event
    else:
        _telegram_senders[str(event)] = sender


def clear_telegram_sender(event: str | None = None) -> None:
    """Remove one event's Telegram channel, or every channel when omitted."""
    if event is None:
        _telegram_senders.clear()
    else:
        _telegram_senders.pop(event, None)


def get_telegram_sender(event: str) -> TelegramSender | None:
    """Return the registered Telegram channel for ``event``, if any."""
    return _telegram_senders.get(event)


async def _today(session: AsyncSession) -> date:
    """Today's date in the timezone configured in the database."""
    zone_name = await settings_service.tz(session)
    return datetime.now(reminders.get_zone(zone_name)).date()


async def bound_subscribers(session: AsyncSession) -> list[BotSubscriber]:
    """Return active chats bound to active users with a confirmed Telegram id."""
    return list(
        (
            await session.scalars(
                select(BotSubscriber)
                .join(User, BotSubscriber.user_id == User.id)
                .where(
                    BotSubscriber.is_active.is_(True),
                    User.is_active.is_(True),
                    User.telegram_id_confirmed.is_(True),
                )
            )
        ).all()
    )


def render_reminder_text(reminder: Reminder, tz_name: str) -> str:
    """Render a reminder Telegram message from its stored schedule fields."""
    start_date = reminders.to_local(reminder.start_at, tz_name).date()
    schedule = reminders.schedule_label(
        reminder.recurrence,
        weekdays=reminders.parse_weekdays(reminder.weekdays),
        month_day=reminder.month_day,
        interval_days=reminder.interval_days,
        start_date=start_date,
    )
    lines = ["Напоминание", "", reminder.title]
    if reminder.notes:
        lines.append(reminder.notes)
    lines.append("")
    lines.append(f"{schedule} · {reminders.format_local(reminder.next_at, tz_name)}")
    return "\n".join(lines)


def render_overdue_text(digest: dict) -> str | None:
    """Render the evening overdue message, or None when nothing is overdue."""
    if not digest["overdue"]:
        return None
    lines = ["⚠️ Просрочено"]
    for entry in digest["overdue"]:
        due = entry["next_due"].strftime("%d.%m.%Y")
        lines.append(f"• {entry['name']} — {fmt_money(entry['amount_rub'])} — {due}")
    return "\n".join(lines)


def _digest_push_body(digest: dict) -> str:
    parts = []
    if digest["due_today"]:
        parts.append(f"Сегодня: {fmt_money(digest['total_today'])}")
    if digest["due_soon"]:
        parts.append(f"Скоро: {fmt_money(digest['total_soon'])}")
    if digest["overdue"]:
        parts.append(f"Просрочено: {fmt_money(digest['total_overdue'])}")
    return " · ".join(parts) or "Нет платежей на сегодня"


def _overdue_push_body(digest: dict) -> str:
    return "\n".join(
        f"{entry['name']} — {fmt_money(entry['amount_rub'])}"
        for entry in digest["overdue"][:3]
    )


def _reminder_push_body(reminder: Reminder) -> str:
    if reminder.notes:
        return f"{reminder.title}\n{reminder.notes}"
    return reminder.title


async def _recipient_owners(session: AsyncSession) -> set[int]:
    """Users with a bound Telegram chat and/or an active push device."""
    subscribers = await bound_subscribers(session)
    owners = {subscriber.user_id for subscriber in subscribers if subscriber.user_id}
    owners |= await push.owners_with_push(session)
    return owners


async def _call_telegram(
    event: str,
    override: TelegramSender | None,
    *args,
) -> int:
    """Invoke the Telegram channel, swallowing transport-level failures."""
    sender = override if override is not None else get_telegram_sender(event)
    if sender is None:
        return 0
    try:
        return await sender(*args)
    except Exception:
        logger.exception("Telegram delivery failed for %s", event)
        return 0


async def deliver_digest(
    factory: async_sessionmaker[AsyncSession] | None = None,
    *,
    telegram_sender: TelegramSender | None = None,
) -> int:
    """Deliver the morning digest to both channels; return send count."""
    factory = factory or SessionLocal
    sent = 0
    async with factory() as session:
        owners = await _recipient_owners(session)
        soon_days = await remind_soon_days(session)
        today_value = await _today(session)
        for owner_id in sorted(owners):
            digest = await collect_digest(
                session, today_value, soon_days, owner_id=owner_id
            )
            text = render_digest(digest, soon_days=soon_days)
            sent += await push.send_push(
                session,
                owner_id,
                "Дайджест на сегодня",
                _digest_push_body(digest),
                {"type": "digest"},
            )
            sent += await _call_telegram(
                MORNING_EVENT, telegram_sender, session, owner_id, text, digest
            )
    return sent


async def deliver_evening(
    factory: async_sessionmaker[AsyncSession] | None = None,
    *,
    telegram_sender: TelegramSender | None = None,
) -> int:
    """Deliver the evening overdue notice to users who have overdues."""
    factory = factory or SessionLocal
    sent = 0
    async with factory() as session:
        owners = await _recipient_owners(session)
        soon_days = await remind_soon_days(session)
        today_value = await _today(session)
        for owner_id in sorted(owners):
            digest = await collect_digest(
                session, today_value, soon_days, owner_id=owner_id
            )
            text = render_overdue_text(digest)
            if text is None:
                continue
            sent += await push.send_push(
                session,
                owner_id,
                "Просроченные платежи",
                _overdue_push_body(digest),
                {"type": "overdue"},
            )
            sent += await _call_telegram(
                EVENING_EVENT, telegram_sender, session, owner_id, text, digest
            )
    return sent


async def deliver_due(
    factory: async_sessionmaker[AsyncSession] | None = None,
    *,
    telegram_sender: TelegramSender | None = None,
) -> int:
    """Deliver all due reminders to both channels and advance their state once."""
    factory = factory or SessionLocal
    now = datetime.now(UTC)
    sent = 0
    async with factory() as session:
        due_reminders = await reminders.due(session, now)
        if not due_reminders:
            return 0
        tz_name = await settings_service.tz(session)
        telegram_available = (
            telegram_sender is not None
            or get_telegram_sender(REMINDER_EVENT) is not None
        )
        subscribers = await bound_subscribers(session) if telegram_available else []
        for reminder in due_reminders:
            text = render_reminder_text(reminder, tz_name)
            push_targets = await push.count_active_push_devices(
                session, reminder.owner_id
            )
            telegram_targets = (
                sum(
                    1
                    for subscriber in subscribers
                    if subscriber.user_id == reminder.owner_id
                )
                if telegram_available
                else 0
            )
            delivered = await push.send_reminder_push(
                session,
                reminder.owner_id,
                "Напоминание",
                _reminder_push_body(reminder),
                {"type": "reminder", "reminder_id": str(reminder.id)},
            )
            delivered += await _call_telegram(
                REMINDER_EVENT, telegram_sender, session, reminder, text
            )
            sent += delivered
            targets = push_targets + telegram_targets
            if targets > 0 and delivered == 0:
                logger.warning(
                    "reminder %s reached 0 of %s target(s); keeping it due",
                    reminder.id,
                    targets,
                )
                continue
            reminder.last_sent_at = now
            if reminder.recurrence == "once":
                reminders.archive_reminder(reminder, now)
                continue
            following = reminders.next_after_send(
                reminder.next_at,
                reminder.recurrence,
                weekdays_raw=reminder.weekdays,
                month_day=reminder.month_day,
                interval_days=reminder.interval_days,
                ends_on=reminder.ends_on,
                tz_name=tz_name,
                now=now,
                anchor_date=reminders.to_local(reminder.start_at, tz_name).date(),
            )
            if following is None:
                reminders.archive_reminder(reminder, now)
            else:
                reminder.next_at = following
        await session.commit()
    return sent

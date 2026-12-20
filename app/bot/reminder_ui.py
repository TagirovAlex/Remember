"""Pure formatting and parsing helpers for the Telegram reminder UI.

These functions never touch the database so they can be unit-tested directly.
Stored reminder times are UTC; rendering always converts them to the configured
time zone before formatting.
"""

from collections.abc import Iterable
from datetime import UTC, date, datetime, time, timedelta

from app.models import Reminder
from app.services.reminders import (
    ensure_utc,
    format_local,
    get_zone,
    next_after,
    parse_weekdays,
    schedule_label,
    to_local,
)


def parse_local_date(raw: str, today: date) -> date | None:
    """Parse «сегодня», «завтра», ``ДД.ММ.ГГГГ`` or ``ГГГГ-ММ-ДД``."""
    value = raw.strip()
    if not value:
        return None
    lowered = value.lower()
    if lowered == "сегодня":
        return today
    if lowered == "завтра":
        return today + timedelta(days=1)
    if "-" in value:
        try:
            return date.fromisoformat(value)
        except ValueError:
            return None
    parts = value.split(".")
    if len(parts) != 3:
        return None
    try:
        day, month, year = (int(part) for part in parts)
        return date(year, month, day)
    except ValueError:
        return None


def parse_local_time(raw: str) -> time | None:
    """Parse ``ЧЧ:ММ`` (a single-digit hour is allowed); return None otherwise."""
    value = raw.strip()
    parts = value.split(":")
    if len(parts) != 2:
        return None
    try:
        hour, minute = (int(part) for part in parts)
        return time(hour, minute)
    except ValueError:
        return None


def parse_local_datetime(raw: str, today: date) -> datetime | None:
    """Parse ``ДД.ММ.ГГГГ ЧЧ:ММ`` or ``ГГГГ-ММ-ДД ЧЧ:ММ`` as a naive datetime."""
    value = raw.strip()
    parts = value.split(maxsplit=1)
    if len(parts) != 2:
        return None
    parsed_date = parse_local_date(parts[0], today)
    parsed_time = parse_local_time(parts[1])
    if parsed_date is None or parsed_time is None:
        return None
    return datetime.combine(parsed_date, parsed_time)


def as_future_local(
    value: datetime, tz_name: str, now: datetime
) -> datetime | None:
    """Attach the local zone to a naive datetime, or None if it is not future."""
    local_value = value.replace(tzinfo=get_zone(tz_name))
    if local_value <= ensure_utc(now):
        return None
    return local_value


def resume_next_at(
    reminder: Reminder, tz_name: str, now: datetime
) -> datetime | None:
    """Return the next future UTC firing when re-enabling a reminder, or None."""
    now_utc = ensure_utc(now)
    if reminder.next_at is not None and ensure_utc(reminder.next_at) > now_utc:
        local_next = to_local(reminder.next_at, tz_name)
        if reminder.ends_on is None or local_next.date() <= reminder.ends_on:
            return ensure_utc(reminder.next_at)
        return None
    zone = get_zone(tz_name)
    local_start = to_local(reminder.start_at, tz_name)
    following = next_after(
        local_start,
        reminder.recurrence,
        now=now_utc.astimezone(zone),
        weekdays=parse_weekdays(reminder.weekdays),
        month_day=reminder.month_day,
        interval_days=reminder.interval_days,
        anchor_date=local_start.date(),
        ends_on=reminder.ends_on,
    )
    return following.astimezone(UTC) if following is not None else None


def _schedule(reminder: Reminder, tz_name: str) -> str:
    start_date = to_local(reminder.start_at, tz_name).date()
    return schedule_label(
        reminder.recurrence,
        weekdays=parse_weekdays(reminder.weekdays),
        month_day=reminder.month_day,
        interval_days=reminder.interval_days,
        start_date=start_date,
    )


def _next_label(reminder: Reminder, tz_name: str) -> str:
    if reminder.next_at is None:
        return "—"
    return format_local(reminder.next_at, tz_name)


def render_reminder_list(reminders: Iterable[Reminder], tz_name: str) -> str:
    """Render the non-archived reminder list grouped into active and stopped."""
    items = [item for item in reminders if item.archived_at is None]
    lines = ["🔔 Напоминания", ""]
    if not items:
        lines.append("Напоминаний нет")
        return "\n".join(lines)

    active = [item for item in items if item.is_active]
    paused = [item for item in items if not item.is_active]
    index = 0
    for title, group in (("Активные", active), ("Остановленные", paused)):
        if not group:
            continue
        lines.append(f"{title}:")
        for reminder in group:
            index += 1
            lines.append(
                f"{index}. {reminder.title} — {_schedule(reminder, tz_name)} — "
                f"{_next_label(reminder, tz_name)}"
            )
        lines.append("")
    return "\n".join(lines).rstrip()


def render_reminder_card(reminder: Reminder, tz_name: str) -> str:
    """Render a single reminder card with status, schedule and notes."""
    start_local = to_local(reminder.start_at, tz_name)
    status = "Активно" if reminder.is_active else "Остановлено"
    kind = "Разовое" if reminder.recurrence == "once" else "Повторяется"
    return "\n".join(
        [
            f"🔔 {reminder.title}",
            "",
            f"Статус: {status}",
            f"Расписание: {_schedule(reminder, tz_name)}",
            f"Начало: {start_local:%d.%m.%Y}",
            f"Следующее: {_next_label(reminder, tz_name)}",
            f"Заметки: {reminder.notes or '—'}",
            f"Тип: {kind}",
        ]
    )


def format_created(reminder: Reminder, tz_name: str) -> str:
    """Render the confirmation message after a reminder is created."""
    return (
        f"✅ Напоминание «{reminder.title}» создано\n"
        f"{_schedule(reminder, tz_name)} · {_next_label(reminder, tz_name)}"
    )

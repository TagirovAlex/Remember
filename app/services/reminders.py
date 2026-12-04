"""Pure helpers and DB queries for standalone reminders.

Recurrence is stored via a few scalar columns on ``Reminder``. All public
functions keep timezone-aware datetimes where possible; SQLite returns naive
datetimes, so every read normalizes them as UTC via :func:`ensure_utc`.
"""

import calendar
from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Reminder

WEEKDAY_LABELS = ("Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс")
RECURRENCE_LABELS = {
    "once": "Разовое",
    "daily": "Ежедневно",
    "weekly": "По дням недели",
    "monthly": "Ежемесячно",
    "yearly": "Ежегодно",
    "interval": "С интервалом",
}
RU_MONTHS = (
    "января",
    "февраля",
    "марта",
    "апреля",
    "мая",
    "июня",
    "июля",
    "августа",
    "сентября",
    "октября",
    "ноября",
    "декабря",
)

_MAX_ITERATIONS = 20000


def ensure_utc(value: datetime) -> datetime:
    """Return ``value`` in UTC; a naive datetime is interpreted as UTC."""
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def get_zone(name: str | None) -> ZoneInfo:
    """Return a ZoneInfo for ``name``, falling back to UTC when unknown."""
    if name:
        try:
            return ZoneInfo(name)
        except (KeyError, TypeError, ValueError):
            pass
    return ZoneInfo("UTC")


def parse_weekdays(raw: str | None) -> list[int]:
    """Parse a CSV of Python weekdays (0=Mon..6=Sun); invalid items are skipped."""
    if not raw:
        return []
    days: set[int] = set()
    for part in str(raw).split(","):
        part = part.strip()
        if not part:
            continue
        try:
            day = int(part)
        except ValueError:
            continue
        if 0 <= day <= 6:
            days.add(day)
    return sorted(days)


def serialize_weekdays(days: Sequence[int]) -> str:
    """Serialize weekdays as a compact CSV string."""
    return ",".join(str(int(day)) for day in days)


def _add_months(value: datetime, months: int, month_day: int | None) -> datetime:
    total = (value.year * 12 + value.month - 1) + months
    year, month = divmod(total, 12)
    month += 1
    day = min(month_day or value.day, calendar.monthrange(year, month)[1])
    return value.replace(year=year, month=month, day=day)


def next_occurrence(
    prev: datetime,
    recurrence: str,
    *,
    weekdays: Sequence[int] = (),
    month_day: int | None = None,
    interval_days: int | None = None,
    anchor_date: date | None = None,
) -> datetime | None:
    """Return the next occurrence strictly after ``prev`` for the schedule.

    The timezone and wall-clock time of ``prev`` are preserved. For yearly
    reminders ``anchor_date`` keeps the original month/day, so 29 February
    returns on the next leap year instead of drifting to 28 February forever.
    Returns None for one-off reminders; raises ValueError for an invalid
    schedule.
    """
    if recurrence == "once":
        return None
    if recurrence == "daily":
        return prev + timedelta(days=1)
    if recurrence == "interval":
        if not interval_days:
            raise ValueError("interval reminders require interval_days")
        return prev + timedelta(days=interval_days)
    if recurrence == "weekly":
        days = set(weekdays)
        if not days:
            raise ValueError("weekly reminders require at least one weekday")
        for offset in range(1, 8):
            candidate = prev + timedelta(days=offset)
            if candidate.weekday() in days:
                return candidate
        raise ValueError("weekly reminders require at least one weekday")
    if recurrence == "monthly":
        return _add_months(prev, 1, month_day)
    if recurrence == "yearly":
        target_year = prev.year + 1
        month = anchor_date.month if anchor_date is not None else prev.month
        day = anchor_date.day if anchor_date is not None else prev.day
        day = min(day, calendar.monthrange(target_year, month)[1])
        return prev.replace(year=target_year, month=month, day=day)
    raise ValueError(f"unknown recurrence: {recurrence}")


def _is_after(value: datetime, reference: datetime) -> bool:
    return ensure_utc(value) > ensure_utc(reference)


def next_after(
    start: datetime,
    recurrence: str,
    *,
    now: datetime,
    weekdays: Sequence[int] = (),
    month_day: int | None = None,
    interval_days: int | None = None,
    anchor_date: date | None = None,
    ends_on: date | None = None,
) -> datetime | None:
    """Return the first occurrence at or after ``start`` that is after ``now``.

    ``ends_on`` is the last allowed local date; occurrences after it and a
    start already past it yield None.
    """
    if ends_on is not None and start.date() > ends_on:
        return None
    if recurrence == "once":
        return start if _is_after(start, now) else None
    cursor = start
    if _is_after(cursor, now):
        return cursor
    for _ in range(_MAX_ITERATIONS):
        following = next_occurrence(
            cursor,
            recurrence,
            weekdays=weekdays,
            month_day=month_day,
            interval_days=interval_days,
            anchor_date=anchor_date,
        )
        if following is None:
            return None
        cursor = following
        if _is_after(cursor, now):
            if ends_on is not None and cursor.date() > ends_on:
                return None
            return cursor
    raise ValueError("recurrence did not advance within the iteration limit")


def initial_next(
    start_local: datetime,
    recurrence: str,
    *,
    now: datetime,
    weekdays: Sequence[int] = (),
    month_day: int | None = None,
    interval_days: int | None = None,
    ends_on: date | None = None,
    anchor_date: date | None = None,
) -> datetime | None:
    """Build the first future firing for a new or reactivated reminder.

    Weekly schedules skip a start date that is not one of the selected
    weekdays. ``ends_on`` is applied after that adjustment as well.
    """
    candidate = next_after(
        start_local,
        recurrence,
        now=now,
        weekdays=weekdays,
        month_day=month_day,
        interval_days=interval_days,
        anchor_date=anchor_date,
        ends_on=ends_on,
    )
    if candidate is None:
        return None
    if recurrence == "weekly" and candidate.weekday() not in set(weekdays):
        candidate = next_occurrence(
            candidate, "weekly", weekdays=weekdays, anchor_date=anchor_date
        )
        if candidate is None:
            return None
        if ends_on is not None and candidate.date() > ends_on:
            return None
    return candidate


def next_after_send(
    next_at: datetime,
    recurrence: str,
    *,
    weekdays_raw: str | None,
    month_day: int | None,
    interval_days: int | None,
    ends_on: date | None,
    tz_name: str,
    now: datetime,
    anchor_date: date | None = None,
) -> datetime | None:
    """Compute the next delivery after a send, or None when the series ends.

    ``anchor_date`` preserves the original local month/day for yearly
    reminders (notably 29 February).
    """
    zone = get_zone(tz_name)
    cursor = ensure_utc(next_at).astimezone(zone)
    weekdays = parse_weekdays(weekdays_raw)
    for _ in range(_MAX_ITERATIONS):
        following = next_occurrence(
            cursor,
            recurrence,
            weekdays=weekdays,
            month_day=month_day,
            interval_days=interval_days,
            anchor_date=anchor_date,
        )
        if following is None:
            return None
        cursor = following
        if not _is_after(cursor, now):
            continue
        if ends_on is not None and cursor.date() > ends_on:
            return None
        return ensure_utc(cursor)
    raise ValueError("recurrence did not advance within the iteration limit")


def schedule_label(
    recurrence: str,
    *,
    weekdays: Sequence[int] = (),
    month_day: int | None = None,
    interval_days: int | None = None,
    start_date: date | None = None,
) -> str:
    """Return a short Russian description of the recurrence schedule."""
    if recurrence == "once":
        return "Разовое"
    if recurrence == "daily":
        return "Ежедневно"
    if recurrence == "weekly":
        if not weekdays:
            return RECURRENCE_LABELS["weekly"]
        return ", ".join(WEEKDAY_LABELS[int(day)] for day in weekdays)
    if recurrence == "monthly":
        if month_day is None:
            return RECURRENCE_LABELS["monthly"]
        return f"{month_day}-го числа"
    if recurrence == "yearly":
        if start_date is not None:
            return f"Ежегодно {start_date.day} {RU_MONTHS[start_date.month - 1]}"
        return RECURRENCE_LABELS["yearly"]
    if recurrence == "interval":
        if interval_days is None:
            return RECURRENCE_LABELS["interval"]
        if interval_days == 1:
            return "Каждый день"
        last_two = interval_days % 100
        last = interval_days % 10
        if last == 1 and last_two != 11:
            unit = "день"
        elif 2 <= last <= 4 and not 12 <= last_two <= 14:
            unit = "дня"
        else:
            unit = "дней"
        return f"Каждые {interval_days} {unit}"
    return recurrence


def to_local(value: datetime, tz_name: str) -> datetime:
    """Convert a stored UTC datetime to the configured local zone."""
    return ensure_utc(value).astimezone(get_zone(tz_name))


def format_local(value: datetime, tz_name: str) -> str:
    """Format a stored datetime as ``DD.MM.YYYY HH:MM`` in the local zone."""
    return to_local(value, tz_name).strftime("%d.%m.%Y %H:%M")


async def upcoming(
    session: AsyncSession, owner_id: int, now: datetime, limit: int = 5
) -> list[Reminder]:
    """Return the owner's active reminders with the nearest future firing."""
    statement = (
        select(Reminder)
        .where(
            Reminder.owner_id == owner_id,
            Reminder.is_active.is_(True),
            Reminder.next_at >= now,
        )
        .order_by(Reminder.next_at)
        .limit(limit)
    )
    return list((await session.scalars(statement)).all())


async def due(
    session: AsyncSession, now: datetime, limit: int = 50
) -> list[Reminder]:
    """Return active reminders whose next firing is due, nearest first."""
    statement = (
        select(Reminder)
        .where(
            Reminder.is_active.is_(True),
            Reminder.next_at <= now,
        )
        .order_by(Reminder.next_at)
        .limit(limit)
    )
    return list((await session.scalars(statement)).all())

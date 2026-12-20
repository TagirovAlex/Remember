"""Pure helpers and DB queries for standalone reminders.

Recurrence is stored via a few scalar columns on ``Reminder``. All public
functions keep timezone-aware datetimes where possible; SQLite returns naive
datetimes, so every read normalizes them as UTC via :func:`ensure_utc`.
"""

import calendar
from collections.abc import Sequence
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Reminder
from app.schemas import ReminderBase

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


def archive_reminder(reminder: Reminder, now: datetime) -> None:
    """Archive a finished reminder: deactivate it and stamp ``archived_at``."""
    reminder.is_active = False
    reminder.archived_at = ensure_utc(now)


def get_zone(name: str | None) -> ZoneInfo:
    """Return a ZoneInfo for ``name``, falling back to UTC when unknown."""
    if name:
        try:
            return ZoneInfo(name)
        except (KeyError, TypeError, ValueError):
            pass
    return ZoneInfo("UTC")


def next_full_hour(local_now: datetime) -> datetime:
    """Return the next whole hour strictly after ``local_now``.

    Preserves the timezone of ``local_now``: 13:45 becomes 14:00, while
    23:30 becomes 00:00 on the following day.
    """
    return local_now.replace(
        minute=0, second=0, microsecond=0
    ) + timedelta(hours=1)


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


def build_schedule(
    data: ReminderBase,
    tz_name: str,
    now_utc: datetime,
    *,
    allow_past_once: bool = False,
) -> tuple[datetime, datetime | None]:
    """Turn validated reminder data into UTC ``(start_at, next_at)``.

    Shared by the web form and the JSON API so both calculate the first firing
    identically. ``allow_past_once`` keeps an already fired one-off editable.
    """
    zone = get_zone(tz_name)
    local_start = datetime.combine(
        data.start_date, time.fromisoformat(data.start_time), tzinfo=zone
    )
    local_next = initial_next(
        local_start,
        data.recurrence,
        now=now_utc.astimezone(zone),
        weekdays=data.weekdays,
        month_day=data.month_day,
        interval_days=data.interval_days,
        ends_on=data.ends_on,
        anchor_date=data.start_date,
    )
    if local_next is None:
        if data.recurrence == "once" and allow_past_once:
            return local_start.astimezone(UTC), None
        if data.recurrence == "once":
            raise ValueError("Разовое напоминание должно быть в будущем")
        raise ValueError("Нет будущих срабатываний в указанном расписании")
    return local_start.astimezone(UTC), local_next.astimezone(UTC)


def reminder_values(data: ReminderBase, start_at: datetime) -> dict:
    """Map validated reminder data to model columns (``next_at`` separate)."""
    values = data.model_dump(exclude={"start_date", "start_time"})
    values["weekdays"] = serialize_weekdays(data.weekdays)
    values["start_at"] = start_at
    return values


def schedule_changed(
    reminder: Reminder, data: ReminderBase, start_at: datetime
) -> bool:
    """Whether the validated schedule differs from the stored reminder."""
    return (
        ensure_utc(reminder.start_at) != start_at
        or reminder.recurrence != data.recurrence
        or parse_weekdays(reminder.weekdays) != data.weekdays
        or reminder.month_day != data.month_day
        or reminder.interval_days != data.interval_days
        or reminder.ends_on != data.ends_on
    )


def apply_reminder_update(
    reminder: Reminder,
    data: ReminderBase,
    start_at: datetime,
    next_at: datetime | None,
    now_utc: datetime,
) -> str:
    """Apply validated values to a reminder.

    Returns ``"finished"`` when reactivating an exhausted one-off series and
    ``"updated"`` otherwise. Raises ValueError when a changed schedule has no
    future occurrence.
    """
    was_active = reminder.is_active
    changed = schedule_changed(reminder, data, start_at)
    if changed and next_at is None:
        raise ValueError("Нет будущих срабатываний в указанном расписании")
    for key, value in reminder_values(data, start_at).items():
        setattr(reminder, key, value)
    if changed:
        reminder.next_at = next_at
    elif data.is_active and not was_active:
        if next_at is None:
            archive_reminder(reminder, now_utc)
            return "finished"
        if reminder.next_at is None or ensure_utc(reminder.next_at) <= now_utc:
            reminder.next_at = next_at
    return "updated"


def toggle_reminder(
    reminder: Reminder, tz_name: str, now_utc: datetime
) -> str:
    """Flip a reminder between active and paused; recompute a stale ``next_at``.

    Returns ``"paused"``, ``"enabled"`` or ``"finished"``.
    """
    reminder.is_active = not reminder.is_active
    if not reminder.is_active:
        return "paused"
    if reminder.next_at is None or ensure_utc(reminder.next_at) <= now_utc:
        zone = get_zone(tz_name)
        local_start = to_local(reminder.start_at, tz_name)
        next_at = initial_next(
            local_start,
            reminder.recurrence,
            now=now_utc.astimezone(zone),
            weekdays=parse_weekdays(reminder.weekdays),
            month_day=reminder.month_day,
            interval_days=reminder.interval_days,
            ends_on=reminder.ends_on,
            anchor_date=local_start.date(),
        )
        if next_at is None:
            archive_reminder(reminder, now_utc)
            return "finished"
        reminder.next_at = next_at.astimezone(UTC)
    return "enabled"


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
    """Return the owner's active non-archived reminders with nearest firing."""
    statement = (
        select(Reminder)
        .where(
            Reminder.owner_id == owner_id,
            Reminder.is_active.is_(True),
            Reminder.archived_at.is_(None),
            Reminder.next_at >= now,
        )
        .order_by(Reminder.next_at)
        .limit(limit)
    )
    return list((await session.scalars(statement)).all())


async def due(
    session: AsyncSession, now: datetime, limit: int = 50
) -> list[Reminder]:
    """Return active non-archived reminders whose next firing is due."""
    statement = (
        select(Reminder)
        .where(
            Reminder.is_active.is_(True),
            Reminder.archived_at.is_(None),
            Reminder.next_at <= now,
        )
        .order_by(Reminder.next_at)
        .limit(limit)
    )
    return list((await session.scalars(statement)).all())


def copy_defaults(reminder: Reminder, tz_name: str, now_utc: datetime) -> dict:
    """Build prefilled reminder form values for a copy with a future start.

    Copies the title, notes, time of day and recurrence schedule; the start
    date moves to the nearest allowed future occurrence. A past ``ends_on`` or
    one that would leave no future firing is cleared. The database is not
    touched.
    """
    zone = get_zone(tz_name)
    now = ensure_utc(now_utc)
    local_now = now.astimezone(zone)
    today = local_now.date()
    original_local = to_local(reminder.start_at, tz_name)
    local_time = time(original_local.hour, original_local.minute)
    recurrence = reminder.recurrence
    weekdays = parse_weekdays(reminder.weekdays)
    month_day = reminder.month_day
    interval_days = reminder.interval_days
    original_date = original_local.date()

    def is_future(day: date) -> bool:
        return datetime.combine(day, local_time, tzinfo=zone) > local_now

    candidate = today
    if recurrence == "weekly":
        selected = set(weekdays)
        if selected:
            for offset in range(8):
                candidate = today + timedelta(days=offset)
                if candidate.weekday() in selected and is_future(candidate):
                    break
            else:
                candidate = today + timedelta(days=1)
        else:
            candidate = today if is_future(today) else today + timedelta(days=1)
    elif recurrence == "monthly":
        day_of_month = month_day if month_day is not None else original_date.day
        year, month = today.year, today.month
        for _ in range(14):
            last_day = calendar.monthrange(year, month)[1]
            candidate = date(year, month, min(day_of_month, last_day))
            if is_future(candidate):
                break
            total = year * 12 + (month - 1) + 1
            year, month = divmod(total, 12)
            month += 1
    elif recurrence == "yearly":
        year = today.year
        for _ in range(10):
            month = original_date.month
            day = original_date.day
            if day <= calendar.monthrange(year, month)[1]:
                candidate = date(year, month, day)
                if is_future(candidate):
                    break
            year += 1
    else:
        candidate = today if is_future(today) else today + timedelta(days=1)
    start_date = candidate

    ends_on = ""
    if recurrence != "once" and reminder.ends_on is not None:
        if reminder.ends_on >= start_date and reminder.ends_on >= today:
            try:
                has_future = (
                    initial_next(
                        datetime.combine(start_date, local_time, tzinfo=zone),
                        recurrence,
                        now=local_now,
                        weekdays=weekdays,
                        month_day=month_day,
                        interval_days=interval_days,
                        ends_on=reminder.ends_on,
                        anchor_date=start_date,
                    )
                    is not None
                )
            except ValueError:
                has_future = False
            if has_future:
                ends_on = reminder.ends_on.isoformat()

    return {
        "title": reminder.title,
        "notes": reminder.notes or "",
        "start_date": start_date.isoformat(),
        "start_time": local_time.strftime("%H:%M"),
        "recurrence": recurrence,
        "weekdays": weekdays,
        "month_day": str(month_day) if month_day is not None else "",
        "interval_days": str(interval_days) if interval_days is not None else "",
        "ends_on": ends_on,
        "is_active": True,
    }

from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

import pytest
from pydantic import ValidationError

from app.schemas import ReminderBase
from app.services import reminders

BASE = datetime(2026, 1, 5, 10, 0, tzinfo=UTC)


def test_next_full_hour_rounds_up_to_next_hour():
    assert reminders.next_full_hour(
        datetime(2026, 5, 10, 13, 45, tzinfo=UTC)
    ) == datetime(2026, 5, 10, 14, 0, tzinfo=UTC)


def test_next_full_hour_rolls_over_midnight():
    assert reminders.next_full_hour(
        datetime(2026, 5, 10, 23, 30, tzinfo=UTC)
    ) == datetime(2026, 5, 11, 0, 0, tzinfo=UTC)


def test_next_full_hour_is_strictly_future():
    assert reminders.next_full_hour(
        datetime(2026, 5, 10, 14, 0, tzinfo=UTC)
    ) == datetime(2026, 5, 10, 15, 0, tzinfo=UTC)
    assert reminders.next_full_hour(
        datetime(2026, 5, 10, 13, 0, 1, 500, tzinfo=UTC)
    ) == datetime(2026, 5, 10, 14, 0, tzinfo=UTC)


def test_next_full_hour_preserves_timezone():
    zone = ZoneInfo("Europe/Moscow")
    result = reminders.next_full_hour(
        datetime(2026, 5, 10, 13, 45, tzinfo=zone)
    )
    assert result == datetime(2026, 5, 10, 14, 0, tzinfo=zone)
    assert result.tzinfo == zone


def test_next_occurrence_daily():
    assert reminders.next_occurrence(BASE, "daily") == datetime(
        2026, 1, 6, 10, 0, tzinfo=UTC
    )


def test_next_occurrence_interval():
    assert reminders.next_occurrence(BASE, "interval", interval_days=3) == datetime(
        2026, 1, 8, 10, 0, tzinfo=UTC
    )


def test_next_occurrence_interval_requires_days():
    with pytest.raises(ValueError):
        reminders.next_occurrence(BASE, "interval")


def test_next_occurrence_weekly_picks_nearest_day():
    # Monday 5 Jan 2026; the next selected day is Wednesday 7 Jan.
    assert reminders.next_occurrence(BASE, "weekly", weekdays=[0, 2, 4]) == datetime(
        2026, 1, 7, 10, 0, tzinfo=UTC
    )


def test_next_occurrence_weekly_requires_days():
    with pytest.raises(ValueError):
        reminders.next_occurrence(BASE, "weekly", weekdays=[])


def test_next_occurrence_monthly_clamps_and_does_not_drift():
    january = datetime(2026, 1, 31, 9, 0, tzinfo=UTC)
    february = reminders.next_occurrence(january, "monthly", month_day=31)
    assert february == datetime(2026, 2, 28, 9, 0, tzinfo=UTC)
    assert reminders.next_occurrence(
        february, "monthly", month_day=31
    ) == datetime(2026, 3, 31, 9, 0, tzinfo=UTC)


def test_next_occurrence_yearly_clamps_leap_day():
    leap = datetime(2024, 2, 29, 9, 0, tzinfo=UTC)
    assert reminders.next_occurrence(leap, "yearly") == datetime(
        2025, 2, 28, 9, 0, tzinfo=UTC
    )


def test_next_occurrence_yearly_keeps_leap_day_with_anchor():
    anchor = date(2024, 2, 29)
    value = datetime(2024, 2, 29, 9, 0, tzinfo=UTC)
    # Five consecutive firings: 2024, 2025, 2026, 2027, 2028.
    occurrences = [value]
    for _ in range(4):
        value = reminders.next_occurrence(
            value, "yearly", anchor_date=anchor
        )
        occurrences.append(value)
    assert len(occurrences) == 5
    assert occurrences[-1] == datetime(2028, 2, 29, 9, 0, tzinfo=UTC)


def test_next_occurrence_once_is_none():
    assert reminders.next_occurrence(BASE, "once") is None


def test_next_occurrence_unknown_recurrence():
    with pytest.raises(ValueError):
        reminders.next_occurrence(BASE, "hourly")


def test_next_after_future_start():
    assert reminders.next_after(BASE, "daily", now=datetime(2026, 1, 1, tzinfo=UTC)) == BASE


def test_next_after_past_daily():
    start = datetime(2026, 1, 1, 10, 0, tzinfo=UTC)
    now = datetime(2026, 1, 3, 10, 0, tzinfo=UTC)
    assert reminders.next_after(start, "daily", now=now) == datetime(
        2026, 1, 4, 10, 0, tzinfo=UTC
    )


def test_next_after_past_once_is_none():
    now = datetime(2026, 1, 6, tzinfo=UTC)
    assert reminders.next_after(BASE, "once", now=now) is None


def test_next_after_weekly():
    now = datetime(2026, 1, 6, 10, 0, tzinfo=UTC)
    assert reminders.next_after(
        BASE, "weekly", now=now, weekdays=[0, 2]
    ) == datetime(2026, 1, 7, 10, 0, tzinfo=UTC)


def test_next_after_respects_ends_on_for_next_occurrence():
    start = datetime(2026, 1, 1, 10, 0, tzinfo=UTC)
    now = datetime(2026, 1, 1, 10, 0, tzinfo=UTC)
    assert (
        reminders.next_after(
            start,
            "daily",
            now=now,
            ends_on=date(2026, 1, 1),
        )
        is None
    )


def test_next_after_returns_none_when_start_after_ends_on():
    start = datetime(2026, 1, 5, 10, 0, tzinfo=UTC)
    now = datetime(2026, 1, 1, 10, 0, tzinfo=UTC)
    assert (
        reminders.next_after(
            start,
            "daily",
            now=now,
            ends_on=date(2026, 1, 4),
        )
        is None
    )


def test_initial_next_aligns_weekly_and_respects_ends_on():
    start = BASE  # Monday 5 Jan 2026
    now = datetime(2026, 1, 1, tzinfo=UTC)
    assert reminders.initial_next(
        start,
        "weekly",
        now=now,
        weekdays=[2],
        ends_on=start.date(),
    ) is None
    assert reminders.initial_next(
        start,
        "weekly",
        now=now,
        weekdays=[2],
        ends_on=date(2026, 1, 7),
    ) == datetime(2026, 1, 7, 10, 0, tzinfo=UTC)


def test_next_after_send_repeats():
    now = datetime(2026, 1, 5, 10, 0, tzinfo=UTC)
    assert reminders.next_after_send(
        BASE,
        "daily",
        weekdays_raw=None,
        month_day=None,
        interval_days=None,
        ends_on=None,
        tz_name="UTC",
        now=now,
    ) == datetime(2026, 1, 6, 10, 0, tzinfo=UTC)


def test_next_after_send_respects_ends_on():
    now = datetime(2026, 1, 5, 10, 0, tzinfo=UTC)
    assert (
        reminders.next_after_send(
            BASE,
            "daily",
            weekdays_raw=None,
            month_day=None,
            interval_days=None,
            ends_on=date(2026, 1, 5),
            tz_name="UTC",
            now=now,
        )
        is None
    )


def test_next_after_send_skips_missed():
    now = datetime(2026, 1, 10, 12, 0, tzinfo=UTC)
    assert reminders.next_after_send(
        BASE,
        "daily",
        weekdays_raw=None,
        month_day=None,
        interval_days=None,
        ends_on=None,
        tz_name="UTC",
        now=now,
    ) == datetime(2026, 1, 11, 10, 0, tzinfo=UTC)


def test_next_after_send_yearly_returns_leap_day_with_anchor():
    anchor = date(2024, 2, 29)
    value = datetime(2024, 2, 29, 9, 0, tzinfo=UTC)
    for _ in range(4):
        value = reminders.next_after_send(
            value,
            "yearly",
            weekdays_raw=None,
            month_day=None,
            interval_days=None,
            ends_on=None,
            tz_name="UTC",
            now=value,
            anchor_date=anchor,
        )
    assert value == datetime(2028, 2, 29, 9, 0, tzinfo=UTC)


def test_schedule_labels():
    assert reminders.schedule_label("once") == "Разовое"
    assert reminders.schedule_label("daily") == "Ежедневно"
    assert reminders.schedule_label("weekly", weekdays=[0, 2, 4]) == "Пн, Ср, Пт"
    assert reminders.schedule_label("monthly", month_day=15) == "15-го числа"
    assert (
        reminders.schedule_label("yearly", start_date=date(2026, 9, 15))
        == "Ежегодно 15 сентября"
    )
    assert reminders.schedule_label("interval", interval_days=1) == "Каждый день"
    assert reminders.schedule_label("interval", interval_days=3) == "Каждые 3 дня"
    assert reminders.schedule_label("interval", interval_days=14) == "Каждые 14 дней"
    assert reminders.schedule_label("interval", interval_days=21) == "Каждые 21 день"


def test_parse_and_serialize_weekdays():
    assert reminders.parse_weekdays(None) == []
    assert reminders.parse_weekdays("4,0,2,2") == [0, 2, 4]
    assert reminders.parse_weekdays("9,x") == []
    assert reminders.serialize_weekdays([0, 2, 4]) == "0,2,4"
    assert reminders.serialize_weekdays([]) == ""


def test_format_local():
    value = datetime(2026, 9, 15, 12, 30, tzinfo=UTC)
    assert reminders.format_local(value, "UTC") == "15.09.2026 12:30"


def _valid(**overrides):
    payload = {
        "title": "Полить цветы",
        "start_date": date(2026, 1, 10),
        "start_time": "10:00",
        "recurrence": "daily",
    }
    payload.update(overrides)
    return ReminderBase(**payload)


def test_reminder_base_valid_normalizes_unused_fields():
    data = _valid(weekdays=[4, 2], month_day=12, interval_days=3)
    assert data.weekdays == []
    assert data.month_day is None
    assert data.interval_days is None


def test_reminder_base_weekly_requires_weekdays():
    with pytest.raises(ValidationError):
        _valid(recurrence="weekly")


def test_reminder_base_weekly_sorts_weekdays():
    data = _valid(recurrence="weekly", weekdays=[4, 0, 2, 2])
    assert data.weekdays == [0, 2, 4]


def test_reminder_base_monthly_requires_month_day():
    with pytest.raises(ValidationError):
        _valid(recurrence="monthly")


def test_reminder_base_interval_requires_interval_days():
    with pytest.raises(ValidationError):
        _valid(recurrence="interval")


def test_reminder_base_ends_on_before_start():
    with pytest.raises(ValidationError):
        _valid(ends_on=date(2026, 1, 9))


def test_reminder_base_rejects_bad_time():
    with pytest.raises(ValidationError):
        _valid(start_time="25:00")

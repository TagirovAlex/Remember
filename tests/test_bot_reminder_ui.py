"""Tests for the pure reminder UI helpers (parsing and rendering)."""

from datetime import UTC, date, datetime

import pytest

from app.bot.reminder_ui import (
    as_future_local,
    format_created,
    parse_local_date,
    parse_local_datetime,
    parse_local_time,
    render_reminder_card,
    render_reminder_list,
    resume_next_at,
)
from app.models import Reminder
from app.services import reminders as reminder_service

TODAY = date(2026, 9, 15)


def _reminder(**overrides) -> Reminder:
    base = {
        "owner_id": 1,
        "title": "Оплатить GPU",
        "notes": "карта",
        "start_at": datetime(2026, 10, 1, 6, 0, tzinfo=UTC),
        "next_at": datetime(2026, 10, 2, 6, 0, tzinfo=UTC),
        "recurrence": "daily",
        "is_active": True,
    }
    base.update(overrides)
    return Reminder(**base)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("сегодня", TODAY),
        ("СЕГОДНЯ", TODAY),
        ("завтра", date(2026, 9, 16)),
        ("Завтра", date(2026, 9, 16)),
        ("01.10.2026", date(2026, 10, 1)),
        ("2026-10-01", date(2026, 10, 1)),
    ],
)
def test_parse_local_date_valid(raw, expected):
    assert parse_local_date(raw, TODAY) == expected


@pytest.mark.parametrize(
    "raw",
    ["", "  ", "вчера", "abc", "31.02.2026", "1.2", "2026/10/01", "01-10-2026"],
)
def test_parse_local_date_invalid(raw):
    assert parse_local_date(raw, TODAY) is None


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("09:05", (9, 5)),
        ("9:30", (9, 30)),
        ("23:59", (23, 59)),
        ("00:00", (0, 0)),
    ],
)
def test_parse_local_time_valid(raw, expected):
    parsed = parse_local_time(raw)
    assert parsed is not None
    assert (parsed.hour, parsed.minute) == expected


@pytest.mark.parametrize(
    "raw", ["", "9", "09", "24:00", "09:60", "09:05:00", "abc", "-1:30"]
)
def test_parse_local_time_invalid(raw):
    assert parse_local_time(raw) is None


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("01.10.2026 09:30", datetime(2026, 10, 1, 9, 30)),
        ("2026-10-01 9:05", datetime(2026, 10, 1, 9, 5)),
        ("завтра 08:00", datetime(2026, 9, 16, 8, 0)),
    ],
)
def test_parse_local_datetime_valid(raw, expected):
    assert parse_local_datetime(raw, TODAY) == expected


@pytest.mark.parametrize(
    "raw",
    ["", "01.10.2026", "09:30", "01.10.2026 25:00", "abc 09:30", "2026-02-30 09:00"],
)
def test_parse_local_datetime_invalid(raw):
    assert parse_local_datetime(raw, TODAY) is None


def test_render_reminder_list_groups_active_and_paused():
    active = _reminder()
    paused = _reminder(
        title="Разовое дело",
        notes=None,
        recurrence="once",
        is_active=False,
        next_at=datetime(2026, 10, 5, 6, 0, tzinfo=UTC),
    )
    text = render_reminder_list([active, paused], "UTC")
    assert text.startswith("🔔 Напоминания")
    assert "Активные:" in text
    assert "Остановленные:" in text
    assert "1. Оплатить GPU — Ежедневно — 02.10.2026 06:00" in text
    assert "2. Разовое дело — Разовое — 05.10.2026 06:00" in text


def test_render_reminder_list_empty():
    text = render_reminder_list([], "UTC")
    assert text == "🔔 Напоминания\n\nНапоминаний нет"


def test_render_reminder_card_recurring():
    text = render_reminder_card(_reminder(), "UTC")
    assert "🔔 Оплатить GPU" in text
    assert "Статус: Активно" in text
    assert "Расписание: Ежедневно" in text
    assert "Начало: 01.10.2026" in text
    assert "Следующее: 02.10.2026 06:00" in text
    assert "Заметки: карта" in text
    assert "Тип: Повторяется" in text


def test_render_reminder_card_once_and_paused():
    reminder = _reminder(recurrence="once", is_active=False, notes=None)
    text = render_reminder_card(reminder, "UTC")
    assert "Статус: Остановлено" in text
    assert "Расписание: Разовое" in text
    assert "Заметки: —" in text
    assert "Тип: Разовое" in text


def test_format_created():
    text = format_created(_reminder(), "UTC")
    assert text == (
        "✅ Напоминание «Оплатить GPU» создано\n"
        "Ежедневно · 02.10.2026 06:00"
    )


def test_as_future_local_accepts_future_and_rejects_past():
    now = datetime(2026, 9, 15, 12, 0, tzinfo=UTC)
    future = as_future_local(datetime(2026, 9, 15, 13, 0), "UTC", now)
    assert future == datetime(2026, 9, 15, 13, 0, tzinfo=UTC)
    assert as_future_local(datetime(2026, 9, 15, 11, 0), "UTC", now) is None
    assert as_future_local(datetime(2026, 9, 15, 12, 0), "UTC", now) is None


def test_resume_next_at_rejects_completed_once():
    reminder = _reminder(
        recurrence="once",
        start_at=datetime(2020, 1, 1, 6, 0, tzinfo=UTC),
        next_at=datetime(2020, 1, 1, 6, 0, tzinfo=UTC),
    )
    now = datetime(2026, 9, 15, 12, 0, tzinfo=UTC)
    assert resume_next_at(reminder, "UTC", now) is None


def test_resume_next_at_advances_recurring_reminder():
    reminder = _reminder(
        recurrence="daily",
        start_at=datetime(2020, 1, 1, 6, 0, tzinfo=UTC),
        next_at=datetime(2020, 1, 2, 6, 0, tzinfo=UTC),
    )
    now = datetime(2026, 9, 15, 12, 0, tzinfo=UTC)
    following = resume_next_at(reminder, "UTC", now)
    assert following is not None
    assert following > now


def test_resume_next_at_keeps_existing_future_firing():
    reminder = _reminder(
        next_at=datetime(2026, 10, 2, 6, 0, tzinfo=UTC),
    )
    now = datetime(2026, 9, 15, 12, 0, tzinfo=UTC)
    assert resume_next_at(reminder, "UTC", now) == datetime(
        2026, 10, 2, 6, 0, tzinfo=UTC
    )


def test_resume_next_at_rejects_existing_firing_after_ends_on():
    reminder = _reminder(
        next_at=datetime(2026, 10, 10, 6, 0, tzinfo=UTC),
        ends_on=date(2026, 10, 5),
    )
    now = datetime(2026, 9, 15, 12, 0, tzinfo=UTC)
    assert resume_next_at(reminder, "UTC", now) is None


def test_resume_next_at_rejects_daily_after_ends_on():
    reminder = _reminder(
        recurrence="daily",
        start_at=datetime(2020, 1, 1, 6, 0, tzinfo=UTC),
        next_at=datetime(2020, 1, 2, 6, 0, tzinfo=UTC),
        ends_on=date(2021, 1, 1),
    )
    now = datetime(2026, 9, 15, 12, 0, tzinfo=UTC)
    assert resume_next_at(reminder, "UTC", now) is None


def test_resume_next_at_keeps_feb_29_anchor_for_yearly():
    reminder = _reminder(
        recurrence="yearly",
        start_at=datetime(2024, 2, 29, 9, 0, tzinfo=UTC),
        next_at=datetime(2024, 2, 29, 9, 0, tzinfo=UTC),
    )
    now = datetime(2027, 3, 1, 12, 0, tzinfo=UTC)
    assert resume_next_at(reminder, "UTC", now) == datetime(
        2028, 2, 29, 9, 0, tzinfo=UTC
    )


def test_yearly_schedule_uses_anchor_date_for_leap_day():
    start = datetime(2024, 2, 29, 9, 0, tzinfo=UTC)
    following = reminder_service.next_after(
        start,
        "yearly",
        now=datetime(2027, 3, 1, 12, 0, tzinfo=UTC),
        anchor_date=start.date(),
    )
    assert following == datetime(2028, 2, 29, 9, 0, tzinfo=UTC)

"""Tests for the main inline bot menu: callbacks, keyboards and list rendering.

Handlers are covered through their pure helpers (parsers, keyboards,
formatters); DB-backed flows reuse the services tested elsewhere.
"""

from datetime import date
from types import SimpleNamespace

import pytest

from app.bot.keyboards import (
    MENU_ACTIONS,
    VALID_RECURRENCES,
    VALID_REMINDER_ACTIONS,
    back_to_menu_keyboard,
    main_menu_keyboard,
    menu_add_kind_callback,
    menu_callback,
    menu_digest_keyboard,
    menu_entries_keyboard,
    menu_kind_keyboard,
    menu_pay_kind_callback,
    parse_menu_add_kind_callback,
    parse_menu_callback,
    parse_menu_pay_kind_callback,
    parse_recurrence_callback,
    parse_reminder_action,
    parse_reminder_callback,
    parse_weekday_callback,
    recurrence_callback,
    recurrence_keyboard,
    reminder_action_callback,
    reminder_callback,
    reminder_card_keyboard,
    reminder_delete_keyboard,
    reminders_keyboard,
    weekday_callback,
    weekday_done_callback,
    weekday_keyboard,
)
from app.services.notify import render_entries


def _buttons(keyboard):
    return [button for row in keyboard.inline_keyboard for button in row]


def test_menu_callback_roundtrip():
    for action in MENU_ACTIONS:
        assert parse_menu_callback(menu_callback(action)) == action


@pytest.mark.parametrize(
    "data",
    [
        None,
        "",
        "menu",
        "menu:",
        "menu:foo",
        "menu:main:x",
        "menu:subs:extra",
        "menu:pay_kind:server",
        "unknown:main",
    ],
)
def test_parse_menu_callback_invalid(data):
    assert parse_menu_callback(data) is None


def test_menu_callback_invalid_action():
    with pytest.raises(ValueError):
        menu_callback("foo")


def test_menu_pay_kind_callback_roundtrip():
    for target_type in ("server", "subscription"):
        assert (
            parse_menu_pay_kind_callback(menu_pay_kind_callback(target_type))
            == target_type
        )


@pytest.mark.parametrize(
    "data",
    [
        None,
        "",
        "menu",
        "menu:",
        "menu:pay_kind",
        "menu:pay_kind:",
        "menu:pay_kind:expense",
        "menu:pay_kind:server:x",
        "menu:pay_kind:server:5",
        "menu:main",
    ],
)
def test_parse_menu_pay_kind_callback_invalid(data):
    assert parse_menu_pay_kind_callback(data) is None


def test_menu_pay_kind_callback_invalid_target_type():
    with pytest.raises(ValueError):
        menu_pay_kind_callback("expense")


def test_menu_add_kind_callback_roundtrip():
    for target_type in ("server", "subscription"):
        assert (
            parse_menu_add_kind_callback(menu_add_kind_callback(target_type))
            == target_type
        )


@pytest.mark.parametrize(
    "data",
    [
        None,
        "",
        "menu:add_kind",
        "menu:add_kind:",
        "menu:add_kind:expense",
        "menu:add_kind:server:x",
        "menu:add_kind:server:5",
        "menu:main",
    ],
)
def test_parse_menu_add_kind_callback_invalid(data):
    assert parse_menu_add_kind_callback(data) is None


def test_menu_add_kind_callback_invalid_target_type():
    with pytest.raises(ValueError):
        menu_add_kind_callback("expense")


def test_menu_callback_data_is_compact():
    for data in (
        menu_callback("dash"),
        menu_pay_kind_callback("subscription"),
        menu_add_kind_callback("subscription"),
    ):
        assert len(data.encode()) <= 64


def test_main_menu_keyboard_buttons():
    buttons = _buttons(main_menu_keyboard())
    assert [b.callback_data for b in buttons] == [
        "menu:subs",
        "menu:servers",
        "menu:reminders",
        "menu:pay",
        "menu:add",
        "menu:dash",
    ]
    assert [b.text for b in buttons] == [
        "📋 Подписки",
        "🖥 Серверы",
        "🔔 Напоминания",
        "💳 Внести оплату",
        "➕ Добавить",
        "📊 Дашборд",
    ]


def test_back_to_menu_keyboard_buttons():
    buttons = _buttons(back_to_menu_keyboard())
    assert [b.callback_data for b in buttons] == ["menu:main"]
    assert buttons[0].text == "🏠 Меню"


def test_menu_kind_keyboard_pay():
    keyboard = menu_kind_keyboard("pay")
    assert [len(row) for row in keyboard.inline_keyboard] == [2, 1]
    buttons = _buttons(keyboard)
    assert [b.callback_data for b in buttons] == [
        "menu:pay_kind:subscription",
        "menu:pay_kind:server",
        "menu:main",
    ]
    assert [b.text for b in buttons] == ["Подписка", "Сервер", "🏠 Меню"]


def test_menu_kind_keyboard_add():
    buttons = _buttons(menu_kind_keyboard("add"))
    assert [b.callback_data for b in buttons] == [
        "menu:add_kind:subscription",
        "menu:add_kind:server",
        "menu:main",
    ]


def test_menu_kind_keyboard_invalid_action():
    with pytest.raises(ValueError):
        menu_kind_keyboard("foo")


def test_menu_entries_keyboard_pay_and_back():
    entries = [
        {"target_type": "server", "target_id": 1},
        {"target_type": "subscription", "target_id": 2},
    ]
    buttons = _buttons(menu_entries_keyboard(entries))
    assert [b.callback_data for b in buttons] == [
        "pay:server:1",
        "pay:subscription:2",
        "menu:main",
    ]
    assert [b.text for b in buttons] == ["📌 1. Оплачено ✓", "📌 2. Оплачено ✓", "🏠 Меню"]


def test_menu_entries_keyboard_empty_only_back():
    buttons = _buttons(menu_entries_keyboard([]))
    assert [b.callback_data for b in buttons] == ["menu:main"]


def test_menu_digest_keyboard_all_sections_plus_back():
    digest = {
        "due_today": [{"target_type": "server", "target_id": 1}],
        "due_soon": [{"target_type": "subscription", "target_id": 2}],
        "overdue": [{"target_type": "server", "target_id": 3}],
    }
    buttons = _buttons(menu_digest_keyboard(digest))
    assert [b.callback_data for b in buttons] == [
        "pay:server:1",
        "pay:subscription:2",
        "pay:server:3",
        "menu:main",
    ]


def test_render_entries_with_items():
    entries = [
        {"name": "Netflix", "amount_rub": 1500, "next_due": date(2026, 10, 1)},
        {"name": "GPU node", "amount_rub": 12000, "next_due": date(2026, 9, 20)},
    ]
    text = render_entries("📡 Подписки", entries, "Подписок нет")
    assert text.startswith("📡 Подписки")
    assert "• Netflix — 1 500 ₽ — до 01.10.2026" not in text
    assert "1. Netflix — 1 500 ₽ — до 01.10.2026" in text
    assert "2. GPU node — 12 000 ₽ — до 20.09.2026" in text


def test_render_entries_empty():
    text = render_entries("🖥 Серверы", [], "Серверов нет")
    assert "🖥 Серверы" in text
    assert "Серверов нет" in text


def test_help_text_mentions_menu():
    from app.bot.handlers import HELP_TEXT

    assert "/menu" in HELP_TEXT


def test_reminder_callback_roundtrip():
    assert parse_reminder_callback(reminder_callback(7)) == 7


@pytest.mark.parametrize(
    "data",
    [None, "", "rem", "rem:", "rem:abc", "rem:0", "rem:-3", "rem:5:x", "ract:toggle:5"],
)
def test_parse_reminder_callback_invalid(data):
    assert parse_reminder_callback(data) is None


def test_reminder_action_callback_roundtrip():
    for action in VALID_REMINDER_ACTIONS:
        assert parse_reminder_action(reminder_action_callback(action, 9)) == (
            action,
            9,
        )


@pytest.mark.parametrize(
    "data",
    [
        None,
        "",
        "ract",
        "ract:",
        "ract:toggle",
        "ract:toggle:",
        "ract:toggle:0",
        "ract:toggle:abc",
        "ract:unknown:5",
        "ract:toggle:5:x",
        "rem:5",
    ],
)
def test_parse_reminder_action_invalid(data):
    assert parse_reminder_action(data) is None


def test_reminder_action_callback_invalid_action():
    with pytest.raises(ValueError):
        reminder_action_callback("unknown", 5)


def test_recurrence_callback_roundtrip():
    for recurrence in VALID_RECURRENCES:
        assert parse_recurrence_callback(recurrence_callback(recurrence)) == recurrence


@pytest.mark.parametrize(
    "data",
    [None, "", "rec", "rec:", "rec:hourly", "rec:once:x", "rwd:1"],
)
def test_parse_recurrence_callback_invalid(data):
    assert parse_recurrence_callback(data) is None


def test_recurrence_callback_invalid_recurrence():
    with pytest.raises(ValueError):
        recurrence_callback("hourly")


def test_weekday_callback_roundtrip():
    for day in range(7):
        assert parse_weekday_callback(weekday_callback(day)) == day
    assert parse_weekday_callback(weekday_done_callback()) == "done"


def test_weekday_callback_invalid_day():
    with pytest.raises(ValueError):
        weekday_callback(7)


@pytest.mark.parametrize(
    "data",
    [None, "", "rwd", "rwd:", "rwd:7", "rwd:-1", "rwd:abc", "rwd:1:x", "rec:1"],
)
def test_parse_weekday_callback_invalid(data):
    assert parse_weekday_callback(data) is None


def test_reminder_callbacks_are_compact():
    for data in (
        reminder_callback(99999),
        reminder_action_callback("delete_yes", 99999),
        recurrence_callback("interval"),
        weekday_callback(6),
        weekday_done_callback(),
    ):
        assert len(data.encode()) <= 64


def test_reminders_keyboard_buttons():
    items = [
        SimpleNamespace(id=1, title="Оплатить GPU"),
        SimpleNamespace(id=2, title="Проверить бэкап"),
    ]
    keyboard = reminders_keyboard(items, "UTC")
    assert [len(row) for row in keyboard.inline_keyboard] == [1, 1, 1, 1]
    buttons = _buttons(keyboard)
    assert [b.callback_data for b in buttons] == [
        "rem:1",
        "rem:2",
        "menu:add_reminder",
        "menu:main",
    ]
    assert [b.text for b in buttons] == [
        "🔔 1. Оплатить GPU",
        "🔔 2. Проверить бэкап",
        "➕ Новое напоминание",
        "🏠 Меню",
    ]


def test_reminders_keyboard_empty():
    buttons = _buttons(reminders_keyboard([], "UTC"))
    assert [b.callback_data for b in buttons] == [
        "menu:add_reminder",
        "menu:main",
    ]


def test_reminder_card_keyboard_active_and_paused():
    active = SimpleNamespace(id=5, is_active=True)
    keyboard = reminder_card_keyboard(active)
    assert [len(row) for row in keyboard.inline_keyboard] == [2, 1, 1]
    buttons = _buttons(keyboard)
    assert [b.callback_data for b in buttons] == [
        "ract:toggle:5",
        "ract:shift:5",
        "ract:delete:5",
        "menu:main",
    ]
    assert [b.text for b in buttons] == [
        "⏸ Пауза",
        "⏱ Перенести",
        "🗑 Удалить",
        "🏠 Меню",
    ]

    paused = SimpleNamespace(id=6, is_active=False)
    paused_buttons = _buttons(reminder_card_keyboard(paused))
    assert paused_buttons[0].text == "▶ Включить"
    assert paused_buttons[0].callback_data == "ract:toggle:6"


def test_reminder_delete_keyboard_buttons():
    buttons = _buttons(reminder_delete_keyboard(5))
    assert [b.callback_data for b in buttons] == [
        "ract:delete_yes:5",
        "rem:5",
    ]
    assert [b.text for b in buttons] == ["Да, удалить", "Нет, назад"]


def test_recurrence_keyboard_buttons():
    keyboard = recurrence_keyboard()
    assert [len(row) for row in keyboard.inline_keyboard] == [2, 2, 2]
    buttons = _buttons(keyboard)
    assert [b.callback_data for b in buttons] == [
        recurrence_callback(recurrence) for recurrence in VALID_RECURRENCES
    ]
    assert [b.text for b in buttons] == [
        "Разовое",
        "Ежедневно",
        "По дням недели",
        "Ежемесячно",
        "Ежегодно",
        "С интервалом",
    ]


def test_weekday_keyboard_marks_selected():
    keyboard = weekday_keyboard({0, 2})
    assert [len(row) for row in keyboard.inline_keyboard] == [3, 2, 2, 2]
    buttons = _buttons(keyboard)
    assert [b.text for b in buttons[:7]] == [
        "Пн ✓",
        "Вт",
        "Ср ✓",
        "Чт",
        "Пт",
        "Сб",
        "Вс",
    ]
    assert [b.callback_data for b in buttons[:7]] == [
        f"rwd:{day}" for day in range(7)
    ]
    assert buttons[7].text == "Готово"
    assert buttons[7].callback_data == "rwd:done"
    assert buttons[8].text == "Отмена"
    assert buttons[8].callback_data == "menu:reminders"
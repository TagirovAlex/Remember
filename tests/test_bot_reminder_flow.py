"""Smoke tests for the reminder bot flow wiring (states and help text)."""

from types import SimpleNamespace

import pytest

from app.bot import handlers
from app.bot.handlers import HELP_TEXT, ReminderAddStates, ReminderShiftStates
from app.bot.keyboards import main_menu_keyboard


def test_reminder_add_states_described():
    assert {state.state for state in ReminderAddStates.__states__} == {
        "ReminderAddStates:title",
        "ReminderAddStates:date",
        "ReminderAddStates:time",
        "ReminderAddStates:recurrence",
        "ReminderAddStates:weekdays",
        "ReminderAddStates:month_day",
        "ReminderAddStates:interval_days",
    }


def test_reminder_shift_state_described():
    assert {state.state for state in ReminderShiftStates.__states__} == {
        "ReminderShiftStates:wait_datetime",
    }


def test_help_text_mentions_reminder_commands():
    assert "/reminders" in HELP_TEXT
    assert "/addreminder" in HELP_TEXT


class _FakeState:
    def __init__(self, state_value: str | None = "ReminderAddStates:title") -> None:
        self.state_value = state_value
        self.cleared = False

    async def get_state(self):
        return self.state_value

    async def clear(self) -> None:
        self.cleared = True
        self.state_value = None


class _FakeMessage:
    def __init__(self) -> None:
        self.chat = SimpleNamespace(id=1)
        self.edited: list[tuple[str, object]] = []
        self.answers: list[str] = []

    async def edit_text(self, text: str, reply_markup=None) -> None:
        self.edited.append((text, reply_markup))

    async def answer(self, text: str, **kwargs) -> None:
        self.answers.append(text)


class _FakeCallback:
    def __init__(self) -> None:
        self.message = _FakeMessage()


class _FakeSession:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *args) -> bool:
        return False


@pytest.mark.parametrize("action", ["main", "reminders"])
async def test_menu_action_clears_fsm_state(action, monkeypatch):
    async def fake_owner(callback):
        return SimpleNamespace(id=1)

    async def fake_list(session, owner_id):
        return "list", main_menu_keyboard()

    monkeypatch.setattr(handlers, "_menu_owner", fake_owner)
    monkeypatch.setattr(handlers, "_reminder_list_data", fake_list)
    monkeypatch.setattr(handlers, "session_factory", lambda: _FakeSession())

    state = _FakeState()
    callback = _FakeCallback()

    await handlers._menu_action(callback, action, state)

    assert state.cleared
    assert callback.message.edited


def test_cancel_handler_registered_before_fsm_state_handlers():
    callbacks = [handler.callback for handler in handlers.router.message.handlers]
    cancel_index = callbacks.index(handlers.cmd_cancel)
    for fsm_handler in (
        handlers.add_enter_name,
        handlers.reminder_add_title,
        handlers.reminder_shift_datetime,
        handlers.expense_enter_name,
    ):
        assert cancel_index < callbacks.index(fsm_handler)


async def test_cancel_clears_reminder_state():
    state = _FakeState("ReminderAddStates:title")
    message = _FakeMessage()

    await handlers.cmd_cancel(message, state)

    assert state.cleared
    assert state.state_value is None
    assert message.answers == ["Отменено"]


async def test_cancel_without_state_reports_nothing_to_cancel():
    state = _FakeState(None)
    message = _FakeMessage()

    await handlers.cmd_cancel(message, state)

    assert not state.cleared
    assert message.answers == ["Нечего отменять"]

import re
from datetime import date
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

Period = Literal["monthly", "quarterly", "yearly"]
Role = Literal["admin", "user"]
Theme = Literal["ops", "paper", "signal"]
THEMES: tuple[str, ...] = ("ops", "paper", "signal")
THEME_LABELS: dict[str, str] = {
    "ops": "Ops-журнал",
    "paper": "Тихая бумага",
    "signal": "Приборная панель",
}

_TIME_RE = re.compile(r"^([01][0-9]|2[0-3]):[0-5][0-9]$")
_RECURRENCES = ("once", "daily", "weekly", "monthly", "yearly", "interval")


def _positive(v: int | None) -> int | None:
    if v is not None and v <= 0:
        raise ValueError("amount_rub must be positive")
    return v


class UserCreate(BaseModel):
    """Payload for creating a user account."""

    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=4, max_length=128)
    role: Role = "user"
    is_active: bool = True


class UserUpdate(BaseModel):
    """Payload for editing a user (password omitted keeps the current one)."""

    role: Role = "user"
    is_active: bool = True
    password: str | None = Field(default=None, min_length=4, max_length=128)


def _positive_telegram_id(v: int | None) -> int | None:
    if v is not None and not (0 < v < 2**63):
        raise ValueError("telegram_id must be in (0, 2^63)")
    return v


class TelegramIdUpdate(BaseModel):
    """Payload for binding the user's Telegram account in /settings."""

    telegram_id: int | None = None

    _telegram_id = field_validator("telegram_id")(_positive_telegram_id)


class ServerBase(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    kind: Literal["gpu", "vm", "dedicated"]
    provider: str = Field(min_length=1, max_length=100)
    location: str | None = None
    ip: str | None = None
    specs: str | None = None
    what_runs: str | None = None
    panel_url: str | None = None
    notes: str | None = None
    amount_rub: int
    period: Period
    next_due: date
    billing_anchor: date | None = None
    is_active: bool = True

    _amount = field_validator("amount_rub")(_positive)


class SubscriptionBase(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    provider: str = Field(min_length=1, max_length=100)
    amount_rub: int
    period: Period
    next_due: date
    billing_anchor: date | None = None
    auto_renewal: bool = True
    status: Literal["active", "paused", "archived"] = "active"
    url: str | None = None
    notes: str | None = None

    _amount = field_validator("amount_rub")(_positive)


class OneTimeExpenseBase(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    amount_rub: int
    paid_date: date
    category: str | None = None
    notes: str | None = None

    _amount = field_validator("amount_rub")(_positive)


class ReminderBase(BaseModel):
    """Validated reminder form data (``start_at`` is built by the caller)."""

    title: str = Field(min_length=1, max_length=200)
    notes: str | None = None
    start_date: date
    start_time: str
    recurrence: Literal[
        "once", "daily", "weekly", "monthly", "yearly", "interval"
    ] = "once"
    weekdays: list[int] = Field(default_factory=list)
    month_day: int | None = None
    interval_days: int | None = None
    ends_on: date | None = None
    is_active: bool = True

    @field_validator("start_time")
    @classmethod
    def _check_start_time(cls, value: str) -> str:
        if not _TIME_RE.fullmatch(value):
            raise ValueError("start_time must be in HH:MM 24h format")
        return value

    @field_validator("weekdays")
    @classmethod
    def _normalize_weekdays(cls, value: list[int]) -> list[int]:
        days: set[int] = set()
        for raw in value:
            day = int(raw)
            if day < 0 or day > 6:
                raise ValueError("weekdays must be between 0 and 6")
            days.add(day)
        return sorted(days)

    @field_validator("month_day")
    @classmethod
    def _check_month_day(cls, value: int | None) -> int | None:
        if value is not None and not 1 <= value <= 31:
            raise ValueError("month_day must be between 1 and 31")
        return value

    @field_validator("interval_days")
    @classmethod
    def _check_interval_days(cls, value: int | None) -> int | None:
        if value is not None and not 1 <= value <= 365:
            raise ValueError("interval_days must be between 1 and 365")
        return value

    @model_validator(mode="after")
    def _check_schedule(self) -> "ReminderBase":
        if self.recurrence == "weekly":
            if not self.weekdays:
                raise ValueError("weekly reminders require at least one weekday")
        else:
            self.weekdays = []

        if self.recurrence == "monthly":
            if self.month_day is None:
                raise ValueError("monthly reminders require month_day")
        else:
            self.month_day = None

        if self.recurrence == "interval":
            if self.interval_days is None:
                raise ValueError("interval reminders require interval_days")
        else:
            self.interval_days = None

        if self.recurrence == "once":
            self.ends_on = None
        elif self.ends_on is not None and self.ends_on < self.start_date:
            raise ValueError("ends_on must not be earlier than start_date")
        return self

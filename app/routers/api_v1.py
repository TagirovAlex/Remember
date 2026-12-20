"""JSON API v1 for the native mobile client.

Authentication uses signed Bearer tokens (the same payload as the web session
cookie: ``sub`` + ``epoch``) with a lifetime from the
``api_access_ttl_minutes`` setting. Remembered devices carry an opaque token
whose SHA-256 digest is stored, letting the client refresh access tokens
without a password or 2FA. Every entity operation is scoped to
``request.state.user.id``; foreign rows are reported as 404.
"""

import hashlib
import secrets
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, ValidationError, field_validator
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import (
    api_access_ttl_seconds,
    authenticate_user,
    create_pending_2fa_cookie,
    create_session_cookie,
    get_current_user,
    get_session_secret,
    verify_pending_2fa_cookie,
)
from app.bot.manager import bot_manager
from app.db import get_session
from app.models import (
    Device,
    OneTimeExpense,
    Payment,
    Reminder,
    Server,
    Subscription,
    User,
)
from app.ratelimit import login_limiter, refresh_limiter, totp_limiter
from app.schemas import (
    OneTimeExpenseBase,
    Period,
    ReminderBase,
    ServerBase,
    SubscriptionBase,
)
from app.services import reminders, twofactor
from app.services import settings as settings_svc
from app.services.billing import collect_digest, mark_paid_once, owned_payments
from app.services.images import delete_image, image_url

router = APIRouter(prefix="/api/v1", tags=["api-v1"])

SessionDep = Annotated[AsyncSession, Depends(get_session)]
UserDep = Annotated[User, Depends(get_current_user)]


async def _require_admin(user: UserDep) -> User:
    """Return the current user when they have the admin role, else raise 403."""
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="Доступ запрещён")
    return user


AdminDep = Annotated[User, Depends(_require_admin)]

_REQUIRED_SERVER_FIELDS = (
    "name",
    "kind",
    "provider",
    "amount_rub",
    "period",
    "next_due",
    "is_active",
)
_REQUIRED_SUBSCRIPTION_FIELDS = (
    "name",
    "provider",
    "amount_rub",
    "period",
    "next_due",
    "auto_renewal",
    "status",
)
_REQUIRED_EXPENSE_FIELDS = ("title", "amount_rub", "paid_date")


class LoginPayload(BaseModel):
    """Credentials for ``POST /auth/login``."""

    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128)
    device_name: str | None = Field(default=None, max_length=100)
    remember_device: bool = True


class TwoFactorPayload(BaseModel):
    """Signed password-step challenge plus a TOTP code.

    The client sends ``device_name``/``remember_device`` again here because the
    short-lived challenge only proves that the password step succeeded.
    """

    challenge: str = Field(min_length=1)
    code: str = Field(min_length=1, max_length=20)
    device_name: str | None = Field(default=None, max_length=100)
    remember_device: bool = True


class RefreshPayload(BaseModel):
    """Opaque device token for renewing an access token without credentials."""

    device_token: str = Field(min_length=1)


class PushTokenPayload(BaseModel):
    """FCM registration token reported by the mobile client."""

    fcm_token: str = Field(min_length=1, max_length=4096)


class PushTogglePayload(BaseModel):
    """Whether push notifications are enabled for a device."""

    enabled: bool


class MePatch(BaseModel):
    """Editable fields of the current user's profile."""

    theme: Literal["ops", "paper", "signal"]


class SettingValuePayload(BaseModel):
    """Partial settings update as ``{key: value}`` pairs."""

    values: dict[str, str | bool | int | float | None]


class PayPayload(BaseModel):
    """Optional overrides for the "paid" action; the date is always today."""

    amount_rub: int | None = None
    notes: str | None = None

    @field_validator("amount_rub")
    @classmethod
    def _check_amount(cls, value: int | None) -> int | None:
        if value is not None and value <= 0:
            raise ValueError("amount_rub must be positive")
        return value


class ServerPatch(BaseModel):
    """Partial update for a server; omitted fields keep their values."""

    name: str | None = Field(default=None, min_length=1, max_length=100)
    kind: Literal["gpu", "vm", "dedicated"] | None = None
    provider: str | None = Field(default=None, min_length=1, max_length=100)
    location: str | None = None
    ip: str | None = None
    specs: str | None = None
    what_runs: str | None = None
    panel_url: str | None = None
    notes: str | None = None
    amount_rub: int | None = None
    period: Period | None = None
    next_due: date | None = None
    billing_anchor: date | None = None
    is_active: bool | None = None

    @field_validator("amount_rub")
    @classmethod
    def _check_amount(cls, value: int | None) -> int | None:
        if value is not None and value <= 0:
            raise ValueError("amount_rub must be positive")
        return value


class SubscriptionPatch(BaseModel):
    """Partial update for a subscription; omitted fields keep their values."""

    name: str | None = Field(default=None, min_length=1, max_length=100)
    provider: str | None = Field(default=None, min_length=1, max_length=100)
    amount_rub: int | None = None
    period: Period | None = None
    next_due: date | None = None
    billing_anchor: date | None = None
    auto_renewal: bool | None = None
    status: Literal["active", "paused", "archived"] | None = None
    url: str | None = None
    notes: str | None = None

    @field_validator("amount_rub")
    @classmethod
    def _check_amount(cls, value: int | None) -> int | None:
        if value is not None and value <= 0:
            raise ValueError("amount_rub must be positive")
        return value


class ExpensePatch(BaseModel):
    """Partial update for a one-off expense."""

    title: str | None = Field(default=None, min_length=1, max_length=200)
    amount_rub: int | None = None
    paid_date: date | None = None
    category: str | None = None
    notes: str | None = None

    @field_validator("amount_rub")
    @classmethod
    def _check_amount(cls, value: int | None) -> int | None:
        if value is not None and value <= 0:
            raise ValueError("amount_rub must be positive")
        return value


class ReminderPatch(BaseModel):
    """Partial update for a reminder; the schedule is rebuilt by the service."""

    title: str | None = Field(default=None, min_length=1, max_length=200)
    notes: str | None = None
    start_date: date | None = None
    start_time: str | None = None
    recurrence: Literal[
        "once", "daily", "weekly", "monthly", "yearly", "interval"
    ] | None = None
    weekdays: list[int] | None = None
    month_day: int | None = None
    interval_days: int | None = None
    ends_on: date | None = None
    is_active: bool | None = None


def _client_key(request: Request) -> str:
    """Return a stable client identifier for rate limiting."""
    return request.client.host if request.client is not None else "unknown"


def _iso_utc(value: datetime | None) -> str | None:
    """Serialize a stored UTC datetime as ISO 8601 with a ``Z`` suffix."""
    if value is None:
        return None
    return reminders.ensure_utc(value).isoformat().replace("+00:00", "Z")


def _get_zone(name: str | None):
    return reminders.get_zone(name)


async def _today(session: AsyncSession) -> date:
    """Today's date in the configured time zone."""
    return datetime.now(_get_zone(await settings_svc.tz(session))).date()


def _hash_device_token(token: str) -> str:
    """Return the SHA-256 hex digest stored for an opaque device token."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


async def _issue_access_token(session: AsyncSession, user: User) -> dict:
    """Build a short-lived signed access token for an authenticated user."""
    secret = await get_session_secret(session)
    ttl = await api_access_ttl_seconds(session)
    token = create_session_cookie(
        secret, user.id, user.session_epoch, ttl, typ="api"
    )
    return {"access_token": token, "token_type": "bearer", "expires_in": ttl}


async def _issue_device_token(
    session: AsyncSession, user: User, name: str | None
) -> tuple[str, Device]:
    """Create a remembered device and return its plaintext token once."""
    device_token = secrets.token_urlsafe(32)
    ttl_days = await settings_svc.api_device_ttl_days(session)
    now = datetime.now(UTC)
    device = Device(
        user_id=user.id,
        name=(name or "").strip() or None,
        platform="android",
        token_hash=_hash_device_token(device_token),
        session_epoch=user.session_epoch,
        created_at=now,
        last_seen_at=now,
        expires_at=now + timedelta(days=ttl_days),
    )
    session.add(device)
    await session.commit()
    await session.refresh(device)
    return device_token, device


async def _auth_success(
    session: AsyncSession,
    user: User,
    *,
    device_name: str | None,
    remember_device: bool,
) -> dict:
    """Return an access token and, when requested, a device token."""
    payload = await _issue_access_token(session, user)
    if remember_device:
        device_token, device = await _issue_device_token(
            session, user, device_name
        )
        payload["device_token"] = device_token
        payload["device_id"] = device.id
    return payload


async def _get_owned(
    session: AsyncSession, model: type, entity_id: int, owner_id: int
):
    """Load an entity by id or raise 404 when missing or owned by another user."""
    entity = await session.get(model, entity_id)
    if entity is None or entity.owner_id != owner_id:
        raise HTTPException(status_code=404, detail="Запись не найдена")
    return entity


def _patch_updates(payload: BaseModel, required: tuple[str, ...]) -> dict:
    """Return explicitly set fields, rejecting nulls for required columns."""
    updates = payload.model_dump(exclude_unset=True)
    for field in required:
        if field in updates and updates[field] is None:
            raise HTTPException(status_code=422, detail=f"{field} must not be null")
    return updates


def _is_duplicate_name_error(exc: IntegrityError, table: str) -> bool:
    """Whether ``exc`` is the per-owner unique-name constraint for ``table``."""
    text = f"{exc.orig} {exc}".lower()
    if f"uq_{table}_owner_name" in text:
        return True
    if "unique constraint failed" not in text:
        return False
    return f"{table}.name" in text and f"{table}.owner_id" in text


def _raise_name_conflict(exc: IntegrityError, table: str, detail: str) -> None:
    """Translate the unique-name violation to 409; re-raise anything else."""
    if _is_duplicate_name_error(exc, table):
        raise HTTPException(status_code=409, detail=detail) from None
    raise exc


async def _record_payment(
    session: AsyncSession,
    target_type: str,
    target_id: int,
    target_model: type,
    amount: int,
    notes: str | None,
    user_id: int,
) -> tuple[Payment, bool, Server | Subscription]:
    """Record today's payment, surviving a concurrent double click.

    A competing request may win the unique ``(target, due_date)`` race between
    our SELECT and COMMIT. In that case we roll back, return the existing
    payment and re-read the target so ``new_next_due`` reflects its state.
    """
    paid_date = await _today(session)
    try:
        payment, created = await mark_paid_once(
            session,
            target_type,
            target_id,
            amount,
            paid_date,
            notes,
            user_id,
            owner_id=user_id,
        )
        await session.commit()
    except IntegrityError:
        await session.rollback()
        payment = await session.scalar(
            select(Payment).where(
                Payment.target_type == target_type,
                Payment.target_id == target_id,
                Payment.paid_date == paid_date,
            )
        )
        if payment is None:
            raise
        created = False
    target = await session.get(target_model, target_id)
    if target is None:
        raise HTTPException(status_code=404, detail="Запись не найдена")
    return payment, created, target


def _server_dict(server: Server) -> dict:
    return {
        "id": server.id,
        "name": server.name,
        "kind": server.kind,
        "provider": server.provider,
        "location": server.location,
        "ip": server.ip,
        "specs": server.specs,
        "what_runs": server.what_runs,
        "panel_url": server.panel_url,
        "notes": server.notes,
        "amount_rub": server.amount_rub,
        "period": server.period,
        "next_due": server.next_due.isoformat(),
        "billing_anchor": (
            server.billing_anchor.isoformat() if server.billing_anchor else None
        ),
        "is_active": server.is_active,
        "image_url": image_url("server", server.id) if server.image else None,
    }


def _subscription_dict(sub: Subscription) -> dict:
    return {
        "id": sub.id,
        "name": sub.name,
        "provider": sub.provider,
        "amount_rub": sub.amount_rub,
        "period": sub.period,
        "next_due": sub.next_due.isoformat(),
        "billing_anchor": (
            sub.billing_anchor.isoformat() if sub.billing_anchor else None
        ),
        "auto_renewal": sub.auto_renewal,
        "status": sub.status,
        "url": sub.url,
        "notes": sub.notes,
        "image_url": image_url("subscription", sub.id) if sub.image else None,
    }


def _expense_dict(expense: OneTimeExpense) -> dict:
    return {
        "id": expense.id,
        "title": expense.title,
        "amount_rub": expense.amount_rub,
        "paid_date": expense.paid_date.isoformat(),
        "category": expense.category,
        "notes": expense.notes,
        "image_url": image_url("expense", expense.id) if expense.image else None,
    }


def _reminder_dict(reminder: Reminder) -> dict:
    return {
        "id": reminder.id,
        "title": reminder.title,
        "notes": reminder.notes,
        "start_at": _iso_utc(reminder.start_at),
        "next_at": _iso_utc(reminder.next_at),
        "recurrence": reminder.recurrence,
        "weekdays": reminders.parse_weekdays(reminder.weekdays),
        "month_day": reminder.month_day,
        "interval_days": reminder.interval_days,
        "ends_on": reminder.ends_on.isoformat() if reminder.ends_on else None,
        "is_active": reminder.is_active,
        "last_sent_at": _iso_utc(reminder.last_sent_at),
        "archived_at": _iso_utc(reminder.archived_at),
    }


def _device_dict(device: Device, current_hash: str | None) -> dict:
    return {
        "id": device.id,
        "name": device.name,
        "platform": device.platform,
        "created_at": _iso_utc(device.created_at),
        "last_seen_at": _iso_utc(device.last_seen_at),
        "expires_at": _iso_utc(device.expires_at),
        "revoked_at": _iso_utc(device.revoked_at),
        "current": (
            current_hash is not None and device.token_hash == current_hash
        ),
        "push_enabled": device.push_enabled,
        "has_push_token": bool(device.fcm_token),
    }


def _payment_dict(payment: Payment) -> dict:
    return {
        "id": payment.id,
        "target_type": payment.target_type,
        "target_id": payment.target_id,
        "amount_rub": payment.amount_rub,
        "due_date": payment.due_date.isoformat(),
        "paid_date": payment.paid_date.isoformat(),
        "paid_by": payment.paid_by,
        "notes": payment.notes,
    }


def _digest_entry(entry: dict) -> dict:
    return {
        "target_type": entry["target_type"],
        "target_id": entry["target_id"],
        "name": entry["name"],
        "kind": entry["kind"],
        "amount_rub": entry["amount_rub"],
        "next_due": entry["next_due"].isoformat(),
    }


async def _target_names(
    session: AsyncSession, owner_id: int
) -> dict[str, dict[int, str]]:
    """Return id -> name maps for the owner's servers and subscriptions."""
    servers = (
        await session.scalars(select(Server).where(Server.owner_id == owner_id))
    ).all()
    subs = (
        await session.scalars(
            select(Subscription).where(Subscription.owner_id == owner_id)
        )
    ).all()
    return {
        "server": {server.id: server.name for server in servers},
        "subscription": {sub.id: sub.name for sub in subs},
    }


async def _user_names(session: AsyncSession) -> dict[int, str]:
    users = (await session.scalars(select(User))).all()
    return {user.id: user.username for user in users}


# --- Authentication -------------------------------------------------------


@router.post("/auth/login", response_model=None)
async def login(
    payload: LoginPayload, request: Request, session: SessionDep
) -> dict | JSONResponse:
    """Authenticate with username/password; return a token or a 2FA challenge."""
    if not login_limiter.allow(_client_key(request)):
        raise HTTPException(
            status_code=429, detail="Слишком много попыток. Попробуйте позже"
        )
    user = await authenticate_user(session, payload.username, payload.password)
    if user is None:
        raise HTTPException(status_code=401, detail="Неверный логин или пароль")
    if twofactor.enabled(user.id):
        secret = await get_session_secret(session)
        challenge = create_pending_2fa_cookie(secret, user.id)
        return JSONResponse(
            status_code=202,
            content={"status": "2fa_required", "challenge": challenge},
        )
    return await _auth_success(
        session,
        user,
        device_name=payload.device_name,
        remember_device=payload.remember_device,
    )


@router.post("/auth/2fa")
async def login_2fa(
    payload: TwoFactorPayload, request: Request, session: SessionDep
) -> dict:
    """Complete login with a TOTP code and return an access token."""
    if not totp_limiter.allow(_client_key(request)):
        raise HTTPException(
            status_code=429, detail="Слишком много попыток. Попробуйте позже"
        )
    secret = await get_session_secret(session)
    user_id = verify_pending_2fa_cookie(payload.challenge, secret)
    if user_id is None:
        raise HTTPException(
            status_code=401, detail="Сессия входа истекла. Войдите снова"
        )
    user = await session.get(User, user_id)
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=401, detail="Сессия входа истекла. Войдите снова"
        )
    if twofactor.enabled(user.id) and not twofactor.verify(user.id, payload.code):
        raise HTTPException(
            status_code=401, detail="Неверный код или сессия входа истекла"
        )
    return await _auth_success(
        session,
        user,
        device_name=payload.device_name,
        remember_device=payload.remember_device,
    )


@router.post("/auth/refresh")
async def refresh(
    payload: RefreshPayload, request: Request, session: SessionDep
) -> dict:
    """Renew an access token from an opaque device token (no password/2FA)."""
    if not refresh_limiter.allow(_client_key(request)):
        raise HTTPException(
            status_code=429, detail="Слишком много попыток. Попробуйте позже"
        )
    device = await session.scalar(
        select(Device).where(
            Device.token_hash == _hash_device_token(payload.device_token)
        )
    )
    now = datetime.now(UTC)
    if device is None or device.revoked_at is not None:
        raise HTTPException(
            status_code=401, detail="Устройство недействительно. Войдите снова"
        )
    if reminders.ensure_utc(device.expires_at) <= now:
        raise HTTPException(
            status_code=401, detail="Устройство недействительно. Войдите снова"
        )
    user = await session.get(User, device.user_id)
    if (
        user is None
        or not user.is_active
        or device.session_epoch != user.session_epoch
    ):
        raise HTTPException(
            status_code=401, detail="Устройство недействительно. Войдите снова"
        )
    device.last_seen_at = now
    ttl_days = await settings_svc.api_device_ttl_days(session)
    device.expires_at = now + timedelta(days=ttl_days)
    await session.commit()
    return await _issue_access_token(session, user)


@router.get("/devices")
async def list_devices(
    user: UserDep, request: Request, session: SessionDep
) -> dict:
    """List the user's remembered devices.

    An optional ``X-Device-Token`` header marks the device that issued the
    current session as ``current``.
    """
    header_token = request.headers.get("x-device-token")
    current_hash = _hash_device_token(header_token) if header_token else None
    devices = (
        await session.scalars(
            select(Device)
            .where(Device.user_id == user.id)
            .order_by(Device.created_at.desc(), Device.id.desc())
        )
    ).all()
    items = [_device_dict(device, current_hash) for device in devices]
    return {"items": items, "total": len(items)}


async def _get_owned_device(
    session: AsyncSession, device_id: int, user_id: int
) -> Device:
    """Load the user's non-revoked device or raise 404."""
    device = await session.get(Device, device_id)
    if device is None or device.user_id != user_id or device.revoked_at is not None:
        raise HTTPException(status_code=404, detail="Устройство не найдено")
    return device


def _push_state(device: Device, status: str = "ok") -> dict:
    return {
        "status": status,
        "push_enabled": device.push_enabled,
        "has_push_token": bool(device.fcm_token),
    }


@router.post("/devices/{device_id}/push")
async def register_push_token(
    device_id: int,
    payload: PushTokenPayload,
    user: UserDep,
    session: SessionDep,
) -> dict:
    """Store an FCM token for the device and move it off any other device."""
    device = await _get_owned_device(session, device_id, user.id)
    first_binding = device.fcm_token is None
    now = datetime.now(UTC)
    await session.execute(
        update(Device)
        .where(Device.fcm_token == payload.fcm_token, Device.id != device.id)
        .values(fcm_token=None, push_updated_at=now)
    )
    device.fcm_token = payload.fcm_token
    if first_binding:
        device.push_enabled = True
    device.push_updated_at = now
    await session.commit()
    await session.refresh(device)
    return _push_state(device)


@router.patch("/devices/{device_id}/push")
async def update_push_settings(
    device_id: int,
    payload: PushTogglePayload,
    user: UserDep,
    session: SessionDep,
) -> dict:
    """Enable or disable push notifications for the device."""
    device = await _get_owned_device(session, device_id, user.id)
    device.push_enabled = payload.enabled
    device.push_updated_at = datetime.now(UTC)
    await session.commit()
    await session.refresh(device)
    return _push_state(device)


@router.delete("/devices/{device_id}/push")
async def clear_push_token(
    device_id: int, user: UserDep, session: SessionDep
) -> dict:
    """Forget the device's FCM token (e.g. the user logged out)."""
    device = await _get_owned_device(session, device_id, user.id)
    device.fcm_token = None
    device.push_updated_at = datetime.now(UTC)
    await session.commit()
    await session.refresh(device)
    return _push_state(device)


@router.delete("/devices/{device_id}")
async def revoke_device(
    device_id: int, user: UserDep, session: SessionDep
) -> dict:
    """Soft-revoke one of the user's remembered devices and its push token."""
    device = await session.get(Device, device_id)
    if device is None or device.user_id != user.id:
        raise HTTPException(status_code=404, detail="Устройство не найдено")
    now = datetime.now(UTC)
    if device.revoked_at is None:
        device.revoked_at = now
    device.fcm_token = None
    device.push_updated_at = now
    await session.commit()
    return {"status": "revoked"}


# --- Profile and dashboard ------------------------------------------------


def _profile_dict(user: User) -> dict:
    """Serialize the public user profile shared by GET and PATCH ``/me``."""
    return {
        "id": user.id,
        "username": user.username,
        "role": user.role,
        "theme": user.theme,
        "telegram_id_confirmed": user.telegram_id_confirmed,
    }


@router.get("/me")
async def me(user: UserDep) -> dict:
    """Return the current user's profile."""
    return _profile_dict(user)


@router.patch("/me")
async def update_me(payload: MePatch, user: UserDep, session: SessionDep) -> dict:
    """Update the current user's profile (currently the UI theme)."""
    user.theme = payload.theme
    await session.commit()
    await session.refresh(user)
    return _profile_dict(user)


@router.get("/dashboard")
async def dashboard(user: UserDep, session: SessionDep) -> dict:
    """Return the mobile dashboard summary for the current user."""
    today = await _today(session)
    soon_days = await settings_svc.remind_soon_days(session)
    digest = await collect_digest(session, today, soon_days, owner_id=user.id)
    upcoming = [
        _digest_entry(entry)
        for entry in (digest["due_today"] + digest["due_soon"])
    ]
    upcoming.sort(key=lambda item: (item["next_due"], item["name"]))
    active_servers = await session.scalar(
        select(func.count())
        .select_from(Server)
        .where(Server.owner_id == user.id, Server.is_active.is_(True))
    )
    active_subscriptions = await session.scalar(
        select(func.count())
        .select_from(Subscription)
        .where(
            Subscription.owner_id == user.id,
            Subscription.status == "active",
        )
    )
    now = datetime.now(UTC)
    reminders_upcoming = [
        _reminder_dict(reminder)
        for reminder in await reminders.upcoming(session, user.id, now, limit=5)
    ]
    return {
        "total_today": digest["total_today"],
        "total_soon": digest["total_soon"],
        "total_overdue": digest["total_overdue"],
        "upcoming": upcoming,
        "active_servers": active_servers or 0,
        "active_subscriptions": active_subscriptions or 0,
        "reminders_upcoming": reminders_upcoming,
    }


# --- Servers --------------------------------------------------------------


@router.get("/servers")
async def list_servers(user: UserDep, session: SessionDep) -> dict:
    servers = (
        await session.scalars(
            select(Server)
            .where(Server.owner_id == user.id)
            .order_by(Server.name)
        )
    ).all()
    items = [_server_dict(server) for server in servers]
    return {"items": items, "total": len(items)}


@router.post("/servers", status_code=201)
async def create_server(
    payload: ServerBase, user: UserDep, session: SessionDep
) -> dict:
    server = Server(**payload.model_dump(), owner_id=user.id)
    session.add(server)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        _raise_name_conflict(
            exc, "servers", "Сервер с таким названием уже существует"
        )
    await session.refresh(server)
    return _server_dict(server)


@router.get("/servers/{server_id}")
async def get_server(server_id: int, user: UserDep, session: SessionDep) -> dict:
    server = await _get_owned(session, Server, server_id, user.id)
    return _server_dict(server)


@router.patch("/servers/{server_id}")
async def update_server(
    server_id: int,
    payload: ServerPatch,
    user: UserDep,
    session: SessionDep,
) -> dict:
    server = await _get_owned(session, Server, server_id, user.id)
    for key, value in _patch_updates(payload, _REQUIRED_SERVER_FIELDS).items():
        setattr(server, key, value)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        _raise_name_conflict(
            exc, "servers", "Сервер с таким названием уже существует"
        )
    await session.refresh(server)
    return _server_dict(server)


@router.delete("/servers/{server_id}")
async def delete_server(server_id: int, user: UserDep, session: SessionDep) -> dict:
    server = await _get_owned(session, Server, server_id, user.id)
    await session.execute(
        delete(Payment).where(
            Payment.target_type == "server", Payment.target_id == server_id
        )
    )
    await session.delete(server)
    await session.commit()
    try:
        await delete_image("server", server_id)
    except ValueError:
        pass
    return {"status": "deleted"}


@router.post("/servers/{server_id}/pay")
async def pay_server(
    server_id: int,
    user: UserDep,
    session: SessionDep,
    payload: PayPayload | None = None,
) -> dict:
    """Record the server payment once per day and roll ``next_due`` over."""
    server = await _get_owned(session, Server, server_id, user.id)
    if not server.is_active:
        raise HTTPException(status_code=404, detail="Запись не найдена")
    amount = (
        payload.amount_rub
        if payload and payload.amount_rub is not None
        else server.amount_rub
    )
    payment, created, target = await _record_payment(
        session,
        "server",
        server_id,
        Server,
        amount,
        payload.notes if payload else None,
        user.id,
    )
    return {
        "status": "ok",
        "already": not created,
        "payment": _payment_dict(payment),
        "new_next_due": target.next_due.isoformat(),
    }


# --- Subscriptions --------------------------------------------------------


@router.get("/subscriptions")
async def list_subscriptions(user: UserDep, session: SessionDep) -> dict:
    subs = (
        await session.scalars(
            select(Subscription)
            .where(Subscription.owner_id == user.id)
            .order_by(Subscription.name)
        )
    ).all()
    items = [_subscription_dict(sub) for sub in subs]
    return {"items": items, "total": len(items)}


@router.post("/subscriptions", status_code=201)
async def create_subscription(
    payload: SubscriptionBase, user: UserDep, session: SessionDep
) -> dict:
    sub = Subscription(**payload.model_dump(), owner_id=user.id)
    session.add(sub)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        _raise_name_conflict(
            exc, "subscriptions", "Подписка с таким названием уже существует"
        )
    await session.refresh(sub)
    return _subscription_dict(sub)


@router.get("/subscriptions/{sub_id}")
async def get_subscription(sub_id: int, user: UserDep, session: SessionDep) -> dict:
    sub = await _get_owned(session, Subscription, sub_id, user.id)
    return _subscription_dict(sub)


@router.patch("/subscriptions/{sub_id}")
async def update_subscription(
    sub_id: int,
    payload: SubscriptionPatch,
    user: UserDep,
    session: SessionDep,
) -> dict:
    sub = await _get_owned(session, Subscription, sub_id, user.id)
    for key, value in _patch_updates(payload, _REQUIRED_SUBSCRIPTION_FIELDS).items():
        setattr(sub, key, value)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        _raise_name_conflict(
            exc, "subscriptions", "Подписка с таким названием уже существует"
        )
    await session.refresh(sub)
    return _subscription_dict(sub)


@router.delete("/subscriptions/{sub_id}")
async def delete_subscription(
    sub_id: int, user: UserDep, session: SessionDep
) -> dict:
    sub = await _get_owned(session, Subscription, sub_id, user.id)
    await session.execute(
        delete(Payment).where(
            Payment.target_type == "subscription", Payment.target_id == sub_id
        )
    )
    await session.delete(sub)
    await session.commit()
    try:
        await delete_image("subscription", sub_id)
    except ValueError:
        pass
    return {"status": "deleted"}


@router.post("/subscriptions/{sub_id}/pay")
async def pay_subscription(
    sub_id: int,
    user: UserDep,
    session: SessionDep,
    payload: PayPayload | None = None,
) -> dict:
    """Record the subscription payment once per day and roll ``next_due``."""
    sub = await _get_owned(session, Subscription, sub_id, user.id)
    if sub.status != "active":
        raise HTTPException(status_code=404, detail="Запись не найдена")
    amount = (
        payload.amount_rub
        if payload and payload.amount_rub is not None
        else sub.amount_rub
    )
    payment, created, target = await _record_payment(
        session,
        "subscription",
        sub_id,
        Subscription,
        amount,
        payload.notes if payload else None,
        user.id,
    )
    return {
        "status": "ok",
        "already": not created,
        "payment": _payment_dict(payment),
        "new_next_due": target.next_due.isoformat(),
    }


# --- One-off expenses -----------------------------------------------------


@router.get("/expenses")
async def list_expenses(user: UserDep, session: SessionDep) -> dict:
    expenses = (
        await session.scalars(
            select(OneTimeExpense)
            .where(OneTimeExpense.owner_id == user.id)
            .order_by(OneTimeExpense.paid_date.desc(), OneTimeExpense.id.desc())
        )
    ).all()
    items = [_expense_dict(expense) for expense in expenses]
    return {"items": items, "total": len(items)}


@router.post("/expenses", status_code=201)
async def create_expense(
    payload: OneTimeExpenseBase, user: UserDep, session: SessionDep
) -> dict:
    expense = OneTimeExpense(**payload.model_dump(), owner_id=user.id)
    session.add(expense)
    await session.commit()
    await session.refresh(expense)
    return _expense_dict(expense)


@router.get("/expenses/{expense_id}")
async def get_expense(
    expense_id: int, user: UserDep, session: SessionDep
) -> dict:
    expense = await _get_owned(session, OneTimeExpense, expense_id, user.id)
    return _expense_dict(expense)


@router.patch("/expenses/{expense_id}")
async def update_expense(
    expense_id: int,
    payload: ExpensePatch,
    user: UserDep,
    session: SessionDep,
) -> dict:
    expense = await _get_owned(session, OneTimeExpense, expense_id, user.id)
    for key, value in _patch_updates(payload, _REQUIRED_EXPENSE_FIELDS).items():
        setattr(expense, key, value)
    await session.commit()
    await session.refresh(expense)
    return _expense_dict(expense)


@router.delete("/expenses/{expense_id}")
async def delete_expense(
    expense_id: int, user: UserDep, session: SessionDep
) -> dict:
    expense = await _get_owned(session, OneTimeExpense, expense_id, user.id)
    await session.delete(expense)
    await session.commit()
    try:
        await delete_image("expense", expense_id)
    except ValueError:
        pass
    return {"status": "deleted"}


# --- Reminders ------------------------------------------------------------


@router.get("/reminders")
async def list_reminders(user: UserDep, session: SessionDep) -> dict:
    rows = (
        await session.scalars(
            select(Reminder)
            .where(
                Reminder.owner_id == user.id,
                Reminder.archived_at.is_(None),
            )
            .order_by(Reminder.is_active.desc(), Reminder.next_at)
        )
    ).all()
    items = [_reminder_dict(reminder) for reminder in rows]
    return {"items": items, "total": len(items)}


@router.get("/reminders/archive")
async def list_archived_reminders(user: UserDep, session: SessionDep) -> dict:
    """Return the owner's archived reminders, most recently archived first."""
    rows = (
        await session.scalars(
            select(Reminder)
            .where(
                Reminder.owner_id == user.id,
                Reminder.archived_at.is_not(None),
            )
            .order_by(Reminder.archived_at.desc(), Reminder.id.desc())
        )
    ).all()
    items = [_reminder_dict(reminder) for reminder in rows]
    return {"items": items, "total": len(items)}


@router.post("/reminders", status_code=201)
async def create_reminder(
    payload: ReminderBase, user: UserDep, session: SessionDep
) -> dict:
    tz_name = await settings_svc.tz(session)
    now = datetime.now(UTC)
    try:
        start_at, next_at = reminders.build_schedule(payload, tz_name, now)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    reminder = Reminder(
        **reminders.reminder_values(payload, start_at),
        next_at=next_at,
        owner_id=user.id,
    )
    session.add(reminder)
    await session.commit()
    await session.refresh(reminder)
    return _reminder_dict(reminder)


@router.get("/reminders/{reminder_id}")
async def get_reminder(
    reminder_id: int, user: UserDep, session: SessionDep
) -> dict:
    reminder = await _get_owned(session, Reminder, reminder_id, user.id)
    return _reminder_dict(reminder)


@router.patch("/reminders/{reminder_id}")
async def update_reminder(
    reminder_id: int,
    payload: ReminderPatch,
    user: UserDep,
    session: SessionDep,
) -> dict:
    reminder = await _get_owned(session, Reminder, reminder_id, user.id)
    if reminder.archived_at is not None:
        raise HTTPException(status_code=409, detail="Напоминание в архиве")
    tz_name = await settings_svc.tz(session)
    now = datetime.now(UTC)
    local_start = reminders.to_local(reminder.start_at, tz_name)
    merged = {
        "title": reminder.title,
        "notes": reminder.notes,
        "start_date": local_start.date(),
        "start_time": local_start.strftime("%H:%M"),
        "recurrence": reminder.recurrence,
        "weekdays": reminders.parse_weekdays(reminder.weekdays),
        "month_day": reminder.month_day,
        "interval_days": reminder.interval_days,
        "ends_on": reminder.ends_on,
        "is_active": reminder.is_active,
    }
    merged.update(payload.model_dump(exclude_unset=True))
    try:
        data = ReminderBase(**merged)
        start_at, next_at = reminders.build_schedule(
            data, tz_name, now, allow_past_once=True
        )
        reminders.apply_reminder_update(reminder, data, start_at, next_at, now)
    except (ValidationError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    await session.commit()
    await session.refresh(reminder)
    return _reminder_dict(reminder)


@router.delete("/reminders/{reminder_id}")
async def delete_reminder(
    reminder_id: int, user: UserDep, session: SessionDep
) -> dict:
    reminder = await _get_owned(session, Reminder, reminder_id, user.id)
    await session.delete(reminder)
    await session.commit()
    return {"status": "deleted"}


@router.post("/reminders/{reminder_id}/toggle")
async def toggle_reminder(
    reminder_id: int, user: UserDep, session: SessionDep
) -> dict:
    """Pause or resume a reminder, recomputing ``next_at`` when resuming."""
    reminder = await _get_owned(session, Reminder, reminder_id, user.id)
    if reminder.archived_at is not None:
        raise HTTPException(status_code=409, detail="Напоминание в архиве")
    tz_name = await settings_svc.tz(session)
    reminders.toggle_reminder(reminder, tz_name, datetime.now(UTC))
    await session.commit()
    await session.refresh(reminder)
    return _reminder_dict(reminder)


# --- Payments -------------------------------------------------------------


@router.get("/payments")
async def list_payments(user: UserDep, session: SessionDep) -> dict:
    """Return the owner's payment history."""
    payments = await owned_payments(session, user.id)
    names = await _target_names(session, user.id)
    user_names = await _user_names(session)
    items = [
        {
            "id": payment.id,
            "target_type": payment.target_type,
            "target_name": names.get(payment.target_type, {}).get(
                payment.target_id
            ),
            "amount_rub": payment.amount_rub,
            "due_date": payment.due_date.isoformat(),
            "paid_date": payment.paid_date.isoformat(),
            "paid_by_username": (
                user_names.get(payment.paid_by) if payment.paid_by else None
            ),
            "notes": payment.notes,
        }
        for payment in payments
    ]
    return {"items": items, "total": len(items)}


# --- Admin ----------------------------------------------------------------


def _setting_default(meta: dict[str, str], tz_name: str) -> str:
    """Effective default for a setting, using the env TZ for ``tz``."""
    return tz_name if meta["key"] == "tz" else meta["default"]


async def _settings_items(session: AsyncSession) -> list[dict]:
    """Return every known setting with its stored value; never leak secrets."""
    tz_name = await settings_svc.tz(session)
    items: list[dict] = []
    for meta in settings_svc.SETTING_META:
        value = await settings_svc.get_setting(session, meta["key"])
        if value is None:
            value = _setting_default(meta, tz_name)
        item = {
            "key": meta["key"],
            "description": meta["description"],
            "type": meta["type"],
            "value": value,
        }
        if meta["key"] == "proxy_password":
            item["has_value"] = bool(value)
            item["value"] = ""
        items.append(item)
    return items


def _normalized_setting_value(raw: str | bool | int | float | None) -> str:
    """Convert a JSON setting value to the string stored in the database."""
    if isinstance(raw, bool):
        return "true" if raw else "false"
    if raw is None:
        return ""
    if isinstance(raw, float) and raw.is_integer():
        return str(int(raw))
    return str(raw).strip()


async def _admin_status(session: AsyncSession) -> dict:
    """Build the bot status and record counts reported to the admin client."""
    status = bot_manager.status()
    bot_info = status.get("bot_info") or {}
    counts = {
        name: await session.scalar(select(func.count()).select_from(model)) or 0
        for name, model in (
            ("users", User),
            ("devices", Device),
            ("servers", Server),
            ("subscriptions", Subscription),
        )
    }
    return {
        "bot": {
            "running": bool(status.get("running")),
            "connected": bool(status.get("connected")),
            "username": bot_info.get("username"),
            "error": status.get("error"),
            "enabled": await settings_svc.bot_enabled(session),
        },
        "counts": counts,
    }


@router.get("/admin/status")
async def admin_status(user: AdminDep, session: SessionDep) -> dict:
    """Return the Telegram bot status and global record counts."""
    return await _admin_status(session)


@router.get("/admin/settings")
async def admin_settings(user: AdminDep, session: SessionDep) -> dict:
    """Return all editable settings; the proxy password is never exposed."""
    return {"items": await _settings_items(session)}


@router.patch("/admin/settings")
async def update_admin_settings(
    payload: SettingValuePayload, user: AdminDep, session: SessionDep
) -> dict:
    """Validate and store partial settings updates, then return the new state."""
    known = {meta["key"] for meta in settings_svc.SETTING_META}
    unknown = sorted(key for key in payload.values if key not in known)
    if unknown:
        raise HTTPException(
            status_code=422,
            detail="Неизвестные настройки: " + ", ".join(unknown),
        )
    updates: dict[str, str] = {}
    for key, raw in payload.values.items():
        value = _normalized_setting_value(raw)
        if key == "proxy_password" and not value:
            # An empty field means "keep the current password".
            continue
        updates[key] = value
    try:
        for key, value in updates.items():
            await settings_svc.set_setting(session, key, value)
        await session.commit()
    except ValueError as exc:
        await session.rollback()
        raise HTTPException(status_code=422, detail=str(exc)) from None
    return {"items": await _settings_items(session)}


@router.post("/admin/bot/start")
async def admin_bot_start(user: AdminDep, session: SessionDep) -> dict:
    """Enable the bot setting, start polling and return the resulting status."""
    await settings_svc.set_setting(session, "bot_enabled", "true")
    await session.commit()
    await bot_manager.start()
    return await _admin_status(session)


@router.post("/admin/bot/stop")
async def admin_bot_stop(user: AdminDep, session: SessionDep) -> dict:
    """Disable the bot setting, stop polling and return the resulting status."""
    await settings_svc.set_setting(session, "bot_enabled", "false")
    await session.commit()
    await bot_manager.stop()
    return await _admin_status(session)

"""Firebase Cloud Messaging (HTTP v1) delivery for scheduled notifications.

Push is optional: when ``FCM_PROJECT_ID`` or ``FCM_CREDENTIALS_FILE`` is not
configured every public function returns 0 without touching the network.
Access tokens are cached in memory until shortly before they expire; a lock
serialises refreshes. Tokens and message bodies are never logged.
"""

import asyncio
import logging
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models import Device, User

logger = logging.getLogger(__name__)

FCM_SCOPE = "https://www.googleapis.com/auth/firebase.messaging"
FCM_ENDPOINT = "https://fcm.googleapis.com/v1/projects/{project_id}/messages:send"
UNREGISTERED_CODES = frozenset(
    {
        "UNREGISTERED",
        "SENDER_ID_MISMATCH",
        "REGISTRATION_TOKEN_NOT_REGISTERED",
    }
)
_RETRY_DELAYS = (1.0, 2.0)
_TOKEN_MARGIN = timedelta(seconds=60)

_credentials: Any | None = None
_credentials_path: str | None = None
_access_token: str | None = None
_access_expiry: datetime | None = None
_token_lock = asyncio.Lock()


def enabled() -> bool:
    """Whether both FCM settings are present."""
    return bool(settings.fcm_project_id and settings.fcm_credentials_file)


def configured() -> bool:
    """Backward-compatible alias for :func:`enabled`."""
    return enabled()


def reset_token_cache() -> None:
    """Drop the cached credentials and access token (used by tests)."""
    global _credentials, _credentials_path, _access_token, _access_expiry
    _credentials = None
    _credentials_path = None
    _access_token = None
    _access_expiry = None


def _expiry_is_fresh(expiry: datetime | None) -> bool:
    """Whether ``expiry`` is at least ``_TOKEN_MARGIN`` in the future."""
    if expiry is None:
        return True
    if expiry.tzinfo is None:
        expiry = expiry.replace(tzinfo=UTC)
    return expiry > datetime.now(UTC) + _TOKEN_MARGIN


def _load_credentials() -> Any:
    """Load and cache service-account credentials for the configured file."""
    global _credentials, _credentials_path, _access_token, _access_expiry
    path = settings.fcm_credentials_file
    if _credentials is None or _credentials_path != path:
        from google.oauth2 import service_account

        _credentials = service_account.Credentials.from_service_account_file(
            path, scopes=[FCM_SCOPE]
        )
        _credentials_path = path
        _access_token = None
        _access_expiry = None
    return _credentials


def _refresh_credentials(credentials: Any) -> None:
    """Refresh credentials using the requests transport (blocking)."""
    from google.auth.transport.requests import Request

    credentials.refresh(Request())


async def _refresh_access_token() -> str | None:
    """Drop the cached token and obtain a fresh one."""
    global _access_token, _access_expiry
    _access_token = None
    _access_expiry = None
    return await _get_access_token()


async def _get_access_token() -> str | None:
    """Return a cached OAuth2 access token, refreshing it when needed.

    Freshness is decided by the cached expiry alone: an expired entry is
    refreshed even when the credentials object still reports ``valid``.
    """
    global _access_token, _access_expiry
    if not configured():
        return None
    async with _token_lock:
        if _access_token and _expiry_is_fresh(_access_expiry):
            return _access_token
        try:
            credentials = await asyncio.to_thread(_load_credentials)
            await asyncio.to_thread(_refresh_credentials, credentials)
            token = credentials.token
            if not token:
                logger.warning("FCM credentials returned no access token")
                return None
            _access_token = token
            _access_expiry = credentials.expiry
            return token
        except Exception:
            logger.warning("could not obtain an FCM access token")
            return None


def build_message(
    token: str,
    title: str,
    body: str,
    data: Mapping[str, object] | None = None,
) -> dict:
    """Build one data-only FCM v1 message; ``data`` values are coerced to strings.

    Data-only messages reach ``RememberMessagingService.onMessageReceived`` both
    in the foreground and in the background, so the Android client can show the
    local notification and archive it. ``title`` and ``body`` are always placed
    in ``data`` and override any values with the same keys passed via ``data``.
    """
    payload = {str(key): str(value) for key, value in (data or {}).items()}
    payload["title"] = title
    payload["body"] = body
    return {
        "token": token,
        "data": payload,
        "android": {"priority": "high"},
    }


def _extract_error_code(response: httpx.Response) -> str | None:
    """Read the FCM ``errorCode`` (or status) from an error response body."""
    try:
        payload = response.json()
    except ValueError:
        return None
    error = payload.get("error") if isinstance(payload, dict) else None
    if not isinstance(error, dict):
        return None
    details = error.get("details")
    if isinstance(details, list):
        for detail in details:
            if isinstance(detail, dict) and detail.get("errorCode"):
                return str(detail["errorCode"])
    status = error.get("status")
    return str(status) if status else None


async def _post(
    client: httpx.AsyncClient,
    url: str,
    access_token: str,
    message: dict,
) -> httpx.Response:
    """Send one message with bearer credentials."""
    return await client.post(
        url,
        headers={"Authorization": f"Bearer {access_token}"},
        json={"message": message},
    )


async def _sleep(delay: float) -> None:
    """Backoff hook kept separate so tests need not wait."""
    await asyncio.sleep(delay)


async def _send_with_retries(
    client: httpx.AsyncClient,
    url: str,
    access_token: str,
    message: dict,
) -> httpx.Response:
    """Send one message, retrying rate limits and server errors."""
    response = await _post(client, url, access_token, message)
    for delay in _RETRY_DELAYS:
        if response.status_code != 429 and response.status_code < 500:
            return response
        await _sleep(delay)
        response = await _post(client, url, access_token, message)
    return response


def _active_device_filter() -> tuple[Any, ...]:
    """Return the WHERE fragment selecting devices eligible for push."""
    now = datetime.now(UTC)
    return (
        Device.revoked_at.is_(None),
        Device.push_enabled.is_(True),
        Device.fcm_token.is_not(None),
        Device.expires_at > now,
    )


async def owners_with_push(session: AsyncSession) -> set[int]:
    """Return owner ids that have at least one active push device."""
    if not configured():
        return set()
    statement = (
        select(Device.user_id)
        .join(User, Device.user_id == User.id)
        .where(User.is_active.is_(True), *_active_device_filter())
    )
    return set((await session.scalars(statement)).all())


async def count_active_push_devices(session: AsyncSession, owner_id: int) -> int:
    """Return how many active push devices the owner currently has."""
    if not configured():
        return 0
    statement = (
        select(func.count())
        .select_from(Device)
        .join(User, Device.user_id == User.id)
        .where(
            User.is_active.is_(True),
            Device.user_id == owner_id,
            *_active_device_filter(),
        )
    )
    value = await session.scalar(statement)
    return int(value or 0)


async def send_push(
    session: AsyncSession,
    owner_id: int,
    title: str,
    body: str,
    data: Mapping[str, object] | None = None,
) -> int:
    """Send a notification to every active device of the owner.

    Returns the number of accepted messages. Tokens FCM reports as
    unregistered are cleared so later runs skip the device.
    """
    if not configured():
        return 0
    devices = list(
        (
            await session.scalars(
                select(Device)
                .join(User, Device.user_id == User.id)
                .where(
                    User.is_active.is_(True),
                    Device.user_id == owner_id,
                    *_active_device_filter(),
                )
            )
        ).all()
    )
    if not devices:
        return 0
    access_token = await _get_access_token()
    if access_token is None:
        return 0
    url = FCM_ENDPOINT.format(project_id=settings.fcm_project_id)
    sent = 0
    cleared = False
    async with httpx.AsyncClient(timeout=10.0) as client:
        for device in devices:
            if not device.fcm_token:
                continue
            message = build_message(device.fcm_token, title, body, data)
            try:
                response = await _send_with_retries(
                    client, url, access_token, message
                )
                if response.status_code in (401, 403):
                    refreshed = await _refresh_access_token()
                    if refreshed is not None:
                        access_token = refreshed
                        response = await _send_with_retries(
                            client, url, access_token, message
                        )
            except httpx.HTTPError:
                logger.warning("FCM request failed for device %s", device.id)
                continue
            if 200 <= response.status_code < 300:
                sent += 1
                continue
            code = _extract_error_code(response)
            if code in UNREGISTERED_CODES:
                device.fcm_token = None
                device.push_updated_at = datetime.now(UTC)
                cleared = True
            else:
                logger.warning(
                    "FCM rejected a message (status %s, code %s)",
                    response.status_code,
                    code,
                )
    if cleared:
        await session.commit()
    return sent


async def send_reminder_push(
    session: AsyncSession,
    owner_id: int,
    title: str,
    body: str,
    data: Mapping[str, object] | None = None,
) -> int:
    """Send a reminder push to the owner's active devices."""
    return await send_push(session, owner_id, title, body, data)

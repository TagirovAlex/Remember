import logging
import secrets
from datetime import UTC, datetime
from typing import Annotated

from fastapi import Depends, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.db import get_session
from app.models import Setting, User
from app.security import (
    hash_password,
    sign_pending_2fa,
    sign_session,
    verify_password,
    verify_pending_2fa,
    verify_session,
)
from app.services import settings as settings_svc

logger = logging.getLogger(__name__)

SESSION_COOKIE = "remember_sid"
PENDING_2FA_COOKIE = "remember_2fa"
PENDING_2FA_TTL_SECONDS = 300
SESSION_SECRET_KEY = "auth_session_secret"
DEFAULT_SESSION_TTL_DAYS = 1
DEFAULT_API_ACCESS_TTL_MINUTES = 60
_LOGIN_PATH = "/login"
_ADMIN_PASSWORD_HASH_KEY = "auth_password_hash"

SessionDep = Annotated[AsyncSession, Depends(get_session)]


def _deny(request: Request, *, detail: str = "Не авторизован") -> HTTPException:
    """Raise 401 for JSON API routes and a 303 redirect for HTML pages."""
    if request.url.path.startswith("/api/"):
        return HTTPException(status_code=401, detail=detail)
    return HTTPException(
        status_code=303,
        detail=detail,
        headers={"Location": _LOGIN_PATH},
    )


async def get_session_secret(session: AsyncSession) -> str:
    """Return the session signing secret.

    Uses SECRET_KEY from the environment when set; otherwise a generated
    random secret stored in the settings table.
    """
    if settings.secret_key:
        return settings.secret_key
    setting = await session.get(Setting, SESSION_SECRET_KEY)
    if setting is not None:
        return setting.value
    secret = secrets.token_hex(32)
    session.add(
        Setting(key=SESSION_SECRET_KEY, value=secret, updated_at=datetime.now(UTC))
    )
    await session.commit()
    return secret


async def session_ttl_seconds(session: AsyncSession) -> int:
    """Web session lifetime in seconds (default 1 day)."""
    try:
        days = await settings_svc.session_ttl_days(session)
    except (TypeError, ValueError):
        days = DEFAULT_SESSION_TTL_DAYS
    return max(1, days) * 24 * 3600


async def api_access_ttl_seconds(session: AsyncSession) -> int:
    """API access token lifetime in seconds (default 60 minutes)."""
    try:
        minutes = await settings_svc.api_access_ttl_minutes(session)
    except (TypeError, ValueError):
        minutes = DEFAULT_API_ACCESS_TTL_MINUTES
    return max(1, minutes) * 60


def create_session_cookie(
    session_secret: str,
    user_id: int,
    epoch: int,
    max_age_seconds: int,
    *,
    typ: str = "web",
) -> str:
    """Build a signed session token with the user id, epoch and token type."""
    return sign_session(
        {"sub": str(user_id), "epoch": epoch, "typ": typ},
        session_secret,
        max_age_seconds,
    )


def cookie_secure(request: Request) -> bool:
    """Whether cookies should carry the ``secure`` flag for this request."""
    return (
        request.headers.get("x-forwarded-proto", "") == "https"
        or request.url.scheme == "https"
    )


def create_pending_2fa_cookie(session_secret: str, user_id: int) -> str:
    """Build a short-lived signed token for the second login step."""
    return sign_pending_2fa(user_id, session_secret, PENDING_2FA_TTL_SECONDS)


def verify_pending_2fa_cookie(token: str | None, session_secret: str) -> int | None:
    """Return the pending-2FA user id, or None when the token is invalid."""
    return verify_pending_2fa(token, session_secret, PENDING_2FA_TTL_SECONDS)


def set_pending_2fa_cookie(
    response: Response, request: Request, token: str
) -> None:
    """Attach the pending-2FA cookie to a response."""
    response.set_cookie(
        PENDING_2FA_COOKIE,
        token,
        max_age=PENDING_2FA_TTL_SECONDS,
        httponly=True,
        samesite="lax",
        secure=cookie_secure(request),
    )


def clear_pending_2fa_cookie(response: Response, request: Request) -> None:
    """Remove the pending-2FA cookie from the client."""
    response.delete_cookie(
        PENDING_2FA_COOKIE,
        path="/",
        secure=cookie_secure(request),
        httponly=True,
        samesite="lax",
    )


async def authenticate_user(
    session: AsyncSession, username: str, password: str
) -> User | None:
    """Return the active user when credentials match, otherwise None."""
    user = await session.scalar(select(User).where(User.username == username))
    if user is None or not user.is_active:
        return None
    if not verify_password(password, user.password_hash):
        return None
    return user


def _bearer_token(request: Request) -> str | None:
    """Return a Bearer token from ``Authorization``.

    Returns None when the header is absent, an empty string for a malformed
    header, and the stripped token otherwise.
    """
    header = request.headers.get("authorization")
    if header is None:
        return None
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer":
        return ""
    return token.strip()


async def _user_from_token(
    session: AsyncSession,
    token: str,
    max_age_seconds: int,
    expected_typ: str,
) -> User | None:
    """Load the active user behind a signed token, or None when invalid."""
    secret = await get_session_secret(session)
    payload = verify_session(token, secret, max_age_seconds)
    if payload is None or payload.get("scope") == "2fa":
        # A pending second-factor token must never authenticate a request.
        return None
    # Legacy tokens without ``typ`` keep working until they expire naturally.
    token_typ = payload.get("typ")
    if token_typ is not None and token_typ != expected_typ:
        return None
    if payload.get("sub") is None:
        return None
    try:
        user_id = int(payload["sub"])
    except (TypeError, ValueError):
        return None
    user = await session.get(User, user_id)
    if user is None or not user.is_active:
        return None
    if payload.get("epoch") != user.session_epoch:
        return None
    return user


async def get_current_user(request: Request, session: SessionDep) -> User:
    """Require a valid Bearer token or session cookie; return the active user.

    A present ``Authorization`` header always wins: a bad token is rejected
    with 401 even when a valid cookie is also supplied. The loaded user is
    attached to ``request.state.user`` for templates.
    """
    token = _bearer_token(request)
    if token is not None:
        if not token:
            raise _deny(request)
        max_age = await api_access_ttl_seconds(session)
        user = await _user_from_token(session, token, max_age, "api")
        if user is None:
            raise _deny(request)
        request.state.user = user
        return user

    cookie = request.cookies.get(SESSION_COOKIE)
    if not cookie:
        raise _deny(request)
    max_age = await session_ttl_seconds(session)
    user = await _user_from_token(session, cookie, max_age, "web")
    if user is None:
        raise _deny(request)
    request.state.user = user
    return user


async def require_admin(request: Request, session: SessionDep) -> None:
    """Require an authenticated user with the admin role."""
    user = await get_current_user(request, session)
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="Доступ запрещён")


async def ensure_admin_user(session: AsyncSession) -> None:
    """Seed the first admin user from the legacy setting or env ADMIN_PASSWORD.

    When at least one user exists the function does nothing. Otherwise an
    ``auth_password_hash`` setting is migrated into the ``admin`` user, else the
    ADMIN_PASSWORD from the environment is used.
    """
    if await session.scalar(select(User)) is not None:
        return
    legacy = await session.get(Setting, _ADMIN_PASSWORD_HASH_KEY)
    if legacy is not None:
        session.add(
            User(username="admin", password_hash=legacy.value, role="admin")
        )
        await session.delete(legacy)
        await session.commit()
        return
    if settings.admin_password:
        session.add(
            User(
                username="admin",
                password_hash=hash_password(settings.admin_password),
                role="admin",
            )
        )
        await session.commit()
        return
    logger.warning(
        "No users in the database and ADMIN_PASSWORD is not set: "
        "the app will start with no accounts"
    )
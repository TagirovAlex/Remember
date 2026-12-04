"""Per-user TOTP second factor backed by the standalone ``tools.totp`` module.

Each user owns two small JSON files under ``data/totp``: one for the confirmed
secret (``user_<id>.json``) and one for an in-progress setup
(``pending_<id>.json``). The store writes atomically and remembers the last
accepted step, so the same code cannot be replayed.
"""

from __future__ import annotations

import io
from pathlib import Path
from typing import Protocol

from app.config import settings
from tools.totp.totp import TOTP, TOTPStore

ISSUER = "Remember"


class _UserLike(Protocol):
    id: int
    username: str


def _base_dir() -> Path:
    """Return the TOTP directory, resolved from the current database path."""
    return Path(settings.database_path).resolve().parent / "totp"


def active_path(user_id: int) -> Path:
    """Path of the confirmed secret file for ``user_id``."""
    return _base_dir() / f"user_{user_id}.json"


def pending_path(user_id: int) -> Path:
    """Path of the in-progress setup file for ``user_id``."""
    return _base_dir() / f"pending_{user_id}.json"


def active(user_id: int) -> TOTP:
    """TOTP wrapper for a user's confirmed secret."""
    return TOTP(str(active_path(user_id)), issuer=ISSUER)


def enabled(user_id: int) -> bool:
    """Whether the user has a confirmed TOTP secret."""
    return active(user_id).enabled


def pending_store(user_id: int) -> TOTPStore:
    """Store for the user's in-progress setup."""
    return TOTPStore(str(pending_path(user_id)))


def begin_setup(user: _UserLike) -> dict:
    """Create a new secret and keep it pending until the first code is confirmed."""
    if enabled(user.id):
        raise ValueError("2FA is already enabled")
    setup = active(user.id).begin_setup(user.username)
    pending_store(user.id).save(setup)
    return setup


def pending_setup(user_id: int) -> dict | None:
    """Return the saved in-progress setup, if any."""
    return pending_store(user_id).load()


def confirm_setup(user_id: int, code: object) -> bool:
    """Confirm a pending setup with the first valid code and persist the secret."""
    setup = pending_setup(user_id)
    if not setup:
        return False
    if not active(user_id).confirm_setup(setup, code):
        return False
    pending_store(user_id).save(None)
    return True


def verify(user_id: int, code: object) -> bool:
    """Verify a login code for the user's confirmed secret."""
    return active(user_id).verify(code)


def disable(user_id: int, code: object) -> bool:
    """Disable 2FA when the supplied code is valid, and drop any pending setup."""
    if not active(user_id).disable(code):
        return False
    pending_store(user_id).save(None)
    return True


def reset(user_id: int) -> None:
    """Remove both secret files for a user; safe to call when none exist."""
    pending_path(user_id).unlink(missing_ok=True)
    active_path(user_id).unlink(missing_ok=True)


def qr_png(uri: str) -> bytes:
    """Render an ``otpauth://`` URI as PNG bytes for a QR code."""
    try:
        import qrcode
    except ImportError as exc:  # pragma: no cover - guarded by the dependency
        raise ImportError(
            "qrcode is required for 2FA QR codes; install qrcode[pil]"
        ) from exc
    image = qrcode.make(uri)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()

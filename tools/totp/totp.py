"""Self-contained TOTP (RFC 6238) second factor, stdlib only.

Extracted from AWG-Router (app/totp.py) and made framework-agnostic:
no Flask/FastAPI/DB imports, no global state. Storage is a small JSON file
with atomic replace; the secret is never logged.

Typical flow:
    t = TOTP("data/totp.json", issuer="My App")
    setup = t.begin_setup("user@example.com")      # show setup["uri"] as QR
    t.confirm_setup(setup["secret"], code)         # user types a code
    ...
    if t.verify(code):                             # on login, consumes the code
        ...

The code is accepted in the current 30 s step and one step around it
(clock drift). A code that was already used is rejected (replay protection)
because the last accepted step is stored together with the secret.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import struct
import threading
import time
from urllib.parse import quote

STEP = 30
DIGITS = 6
WINDOW = 1  # accept the previous/next 30 s step for clock drift


# ---------------------------------------------------------------- primitives
def new_secret(nbytes: int = 20) -> str:
    """Random base32 secret, 160 bit (same size as most authenticator apps use)."""
    return base64.b32encode(secrets.token_bytes(nbytes)).decode().rstrip("=")


def _key(secret: str) -> bytes:
    s = secret.upper().replace(" ", "").replace("-", "")
    return base64.b32decode(s + "=" * (-len(s) % 8))


def code_at(secret: str, counter: int, digits: int = DIGITS) -> str:
    """HOTP/TOTP value for an explicit time counter (step number)."""
    digest = hmac.new(_key(secret), struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    value = (struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF)
    return str(value % (10 ** digits)).zfill(digits)


def _ascii_digits(value: object) -> str:
    """Normalise ۱۲۳ / ١٢٣ / full-width digits to ASCII; keep only decimals."""
    return "".join(str(int(ch)) for ch in str(value or "") if ch.isdecimal())


def match(secret: str, code: object, now: float | None = None,
          after: int = -1, window: int = WINDOW, digits: int = DIGITS) -> int | None:
    """Return the step number the code belongs to, or None.

    ``after`` is the last already used step; pass it to reject replays.
    """
    code = _ascii_digits(code)
    if len(code) != digits:
        return None
    current = int((time.time() if now is None else now) // STEP)
    for step in range(current - window, current + window + 1):
        if step > after and hmac.compare_digest(code_at(secret, step, digits), code):
            return step
    return None


def provisioning_uri(secret: str, account: str = "", issuer: str = "App",
                     digits: int = DIGITS, step: int = STEP) -> str:
    """otpauth:// URI for a QR code. Any authenticator app can scan it."""
    label = quote(f"{issuer}:{account}" if account else issuer)
    return (
        f"otpauth://totp/{label}?secret={secret}"
        f"&issuer={quote(issuer)}&algorithm=SHA1&digits={digits}&period={step}"
    )


# ---------------------------------------------------------------- file store
def _fsync_dir(path: str) -> None:
    try:
        fd = os.open(path, os.O_RDONLY)
    except OSError:  # Windows cannot open a directory; there is no fsync either
        return
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


class TOTPStore:
    """JSON file: {"secret", "since", "last_step"}; absent file = 2FA off.

    The file is re-read when its mtime changes, so removing it (an emergency
    "2fa-off" command) takes effect without restarting the process.
    """

    def __init__(self, path: str):
        self.path = path
        self._lock = threading.RLock()
        self._cache: tuple[float | None, dict | None] = (None, None)

    def load(self) -> dict | None:
        try:
            mtime = os.stat(self.path).st_mtime
        except OSError:
            self._cache = (None, None)
            return None
        if self._cache[0] == mtime and self._cache[1] is not None:
            return dict(self._cache[1])
        try:
            with open(self.path, encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, dict) or not data.get("secret"):
                return None
            _key(data["secret"])  # validate base32 early
        except (OSError, ValueError):
            return None
        self._cache = (mtime, data)
        return dict(data)

    def save(self, data: dict | None) -> None:
        with self._lock:
            if data is None:
                try:
                    os.remove(self.path)
                    _fsync_dir(os.path.dirname(self.path) or ".")
                except FileNotFoundError:
                    pass
                self._cache = (None, None)
                return

            os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
            tmp = self.path + ".tmp"
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(data, f)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, self.path)
            _fsync_dir(os.path.dirname(self.path) or ".")
            self._cache = (None, None)


# ---------------------------------------------------------------- high level
class TOTP:
    """Enable / confirm / verify TOTP for one account (one secret file).

    ``confirm_setup`` deliberately takes the secret back from the caller:
    keep it in the server-side session between setup and confirmation.
    That works with several worker processes and never trusts the client.
    """

    SETUP_TTL = 1800  # a setup attempt is valid for 30 minutes

    def __init__(self, path: str, issuer: str = "App",
                 digits: int = DIGITS, step: int = STEP, window: int = WINDOW):
        self.store = TOTPStore(path)
        self.issuer = issuer
        self.digits = digits
        self.step = step
        self.window = window

    @property
    def enabled(self) -> bool:
        return self.store.load() is not None

    def begin_setup(self, account: str = "") -> dict:
        """Create a new secret. Show ``uri`` as a QR code, keep ``secret`` server-side."""
        secret = new_secret()
        return {
            "secret": secret,
            "uri": provisioning_uri(secret, account, self.issuer,
                                    self.digits, self.step),
            "created": time.time(),
        }

    def setup_expired(self, setup: dict) -> bool:
        return time.time() - float(setup.get("created", 0)) > self.SETUP_TTL

    def confirm_setup(self, setup: dict, code: object) -> bool:
        """First valid code proves the app is bound; only then the secret is saved."""
        if self.enabled or not setup or self.setup_expired(setup):
            return False
        step = match(setup["secret"], code, window=self.window, digits=self.digits)
        if step is None:
            return False
        self.store.save({"secret": setup["secret"], "since": time.time(),
                         "last_step": step})
        return True

    def verify(self, code: object) -> bool:
        """Check a login code and remember it, so the same code cannot be used twice."""
        data = self.store.load()
        if not data:
            return False
        step = match(data["secret"], code, after=int(data.get("last_step", -1)),
                     window=self.window, digits=self.digits)
        if step is None:
            return False
        data["last_step"] = step
        self.store.save(data)
        return True

    def disable(self, code: object) -> bool:
        """Turn 2FA off, but only with a valid current code."""
        if not self.verify(code):
            return False
        self.store.save(None)
        return True


# --------------------------------------------------------------------- CLI
def _main() -> int:
    import argparse
    import getpass

    parser = argparse.ArgumentParser(description="TOTP setup / verify / disable")
    parser.add_argument("--path", default="totp.json", help="secret file")
    parser.add_argument("--issuer", default="App")
    parser.add_argument("command", choices=("setup", "verify", "disable", "status"))
    parser.add_argument("code", nargs="?")
    args = parser.parse_args()

    totp = TOTP(args.path, issuer=args.issuer)

    if args.command == "status":
        print("enabled" if totp.enabled else "disabled")
        return 0
    if args.command == "setup":
        setup = totp.begin_setup()
        print("secret:", setup["secret"])
        print("uri:   ", setup["uri"])
        code = args.code or getpass.getpass("code from the app: ")
        if not totp.confirm_setup(setup, code):
            print("wrong or expired code; nothing saved")
            return 1
        print("2FA enabled")
        return 0
    if not totp.enabled:
        print("2FA is not enabled")
        return 1
    code = args.code or getpass.getpass("code from the app: ")
    if args.command == "verify":
        ok = totp.verify(code)
        print("ok" if ok else "wrong code")
        return 0 if ok else 1
    print("disabled" if totp.disable(code) else "wrong code")
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())

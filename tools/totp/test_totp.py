"""Run: python -m unittest tools/totp/test_totp.py  (or pytest)."""
from __future__ import annotations

import base64
import os
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from totp import TOTP, code_at, match, new_secret, provisioning_uri  # noqa: E402

SECRET = base64.b32encode(b"12345678901234567890").decode()


class TOTPTest(unittest.TestCase):
    def test_rfc6238_vectors(self):
        # RFC 6238, SHA-1: the last six digits of the eight-digit codes
        for ts, code in ((59, "287082"), (1111111109, "081804"),
                         (1234567890, "005924"), (2000000000, "279037")):
            self.assertEqual(code_at(SECRET, ts // 30), code)

    def test_match_window_and_replay(self):
        now = 1234567890
        code = code_at(SECRET, now // 30)
        self.assertEqual(match(SECRET, code, now), now // 30)
        self.assertEqual(match(SECRET, code[:3] + " " + code[3:], now + 30), now // 30)
        self.assertIsNone(match(SECRET, code, now + 90))
        self.assertIsNone(match(SECRET, code, now, after=now // 30))
        self.assertIsNone(match(SECRET, "12345", now))

    def test_unicode_digits(self):
        now = 1234567890
        code = code_at(SECRET, now // 30)
        persian = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")
        self.assertIsNotNone(match(SECRET, code.translate(persian), now))

    def test_secret_and_uri(self):
        secret = new_secret()
        self.assertGreaterEqual(len(secret), 32)
        uri = provisioning_uri(secret, "user@example.com", "My App")
        self.assertIn("otpauth://totp/", uri)
        self.assertIn("secret=" + secret, uri)
        self.assertIn("issuer=My%20App", uri)

    def test_setup_verify_replay_disable(self):
        with tempfile.TemporaryDirectory() as d:
            t = TOTP(os.path.join(d, "totp.json"), issuer="Test")
            self.assertFalse(t.enabled)

            setup = t.begin_setup("user")
            good = code_at(setup["secret"], int(time.time() // 30))

            self.assertFalse(t.confirm_setup(setup, "000000"))
            self.assertFalse(t.enabled)
            self.assertTrue(t.confirm_setup(setup, good))
            self.assertTrue(t.enabled)

            # the same code is already used -> replay rejected
            self.assertFalse(t.verify(good))

            # a fresh code works, then 2FA can be turned off with it
            fresh = code_at(setup["secret"], int(time.time() // 30) + 1)
            self.assertTrue(t.disable(fresh))
            self.assertFalse(t.enabled)

    def test_setup_expires(self):
        with tempfile.TemporaryDirectory() as d:
            t = TOTP(os.path.join(d, "totp.json"))
            setup = t.begin_setup()
            setup["created"] -= t.SETUP_TTL + 1
            code = code_at(setup["secret"], int(time.time() // 30))
            self.assertFalse(t.confirm_setup(setup, code))


if __name__ == "__main__":
    unittest.main()

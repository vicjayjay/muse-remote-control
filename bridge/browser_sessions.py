"""Opt-in, expiring browser sessions; raw cookie and pairing token never stored."""
import hashlib
import hmac
import json
import os
import re
import secrets
import tempfile
import time
from http.cookies import SimpleCookie, CookieError
from pathlib import Path

COOKIE = "__Secure-skydive-session"
TTL = 7 * 24 * 60 * 60
MAX_SESSIONS = 10
SESSION = re.compile(r"[A-Za-z0-9_-]{43}")


class BrowserSessions:
    def __init__(self, home, token):
        self.file = Path(home) / "browser-sessions.json"
        self.token = token

    def _hash(self, value):
        return hmac.new(self.token.encode("utf-8"), value.encode("ascii"), hashlib.sha256).hexdigest()

    def _load(self):
        if not self.file.exists():
            return []
        if self.file.is_symlink() or not self.file.is_file() or self.file.stat().st_size > 65536:
            raise ValueError("session store not verified")
        with self.file.open(encoding="utf-8") as fh:
            rows = json.load(fh)
        if not isinstance(rows, list) or any(not isinstance(x, dict) for x in rows):
            raise ValueError("session store malformed")
        return rows

    def _active(self):
        now = time.time()
        return [x for x in self._load()
                if isinstance(x.get("digest"), str)
                and isinstance(x.get("created"), (int,float))
                and isinstance(x.get("expires"), (int,float))
                and x["created"] <= now < x["expires"]
                and 0 < x["expires"]-x["created"] <= TTL]

    def _save(self, rows):
        self.file.parent.mkdir(parents=True, exist_ok=True)
        pending = None
        try:
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8",
                    prefix=".browser-sessions-", dir=self.file.parent, delete=False) as fh:
                pending = Path(fh.name)
                json.dump(rows, fh)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(pending, self.file)
        finally:
            if pending is not None:
                pending.unlink(missing_ok=True)

    @staticmethod
    def cookie(headers):
        try:
            c = SimpleCookie()
            c.load(headers.get("cookie", ""))
            value = c[COOKIE].value if COOKIE in c else ""
            return value if SESSION.fullmatch(value) else None
        except (CookieError, ValueError):
            return None

    def valid(self, headers):
        value = self.cookie(headers)
        if not value or not self.token:
            return None
        digest = self._hash(value)
        try:
            for row in self._active():
                if hmac.compare_digest(digest, row["digest"]):
                    return row["expires"]
        except (OSError, ValueError, TypeError):
            return None
        return None

    def remember(self, headers):
        if not self.token:
            raise ValueError("pairing not configured")
        rows = self._active()
        old = self.cookie(headers)
        if old:
            digest = self._hash(old)
            rows = [row for row in rows if row["digest"] != digest]
        value = secrets.token_urlsafe(32)
        now = time.time()
        rows = rows[-(MAX_SESSIONS-1):] + [{"digest":self._hash(value),
                    "created":now,"expires":now+TTL}]
        self._save(rows)
        return value, int(now+TTL)

    def forget(self, headers):
        value = self.cookie(headers)
        if value and self.token:
            digest = self._hash(value)
            self._save([row for row in self._active() if row["digest"] != digest])

    @staticmethod
    def header(value="", age=0):
        return f"{COOKIE}={value}; Max-Age={age}; Path=/skydive; HttpOnly; SameSite=Strict; Secure"

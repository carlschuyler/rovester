"""A demo instance (ROVESTER_DEMO=true): visitors get in only by a guest link from another site,
and each gets a user of their own, made at that moment and seeded with the canned data in
demo/seed.json (a plan and the places visited), so no visitor sees another's changes. The database
is always in memory: a restart forgets every visitor.

The guest link is the one morsor and gnfj take: /login/guest?t=<payload>.<sig>, where payload is
unpadded base64url of {"exp": <unix seconds>, "nonce": "<random>"} and sig is unpadded base64url of
HMAC-SHA256 over the payload's ASCII, keyed with MORSOR_GUEST_KEY (one key for the demo suite).
Each nonce works once."""
import base64
import hashlib
import hmac
import json
import os
import secrets
import threading
import time
from pathlib import Path

import accounts
import db

SEED = Path(__file__).parent / "demo" / "seed.json"
SKEW = 10  # seconds of clock difference allowed
KEY_VAR = "MORSOR_GUEST_KEY"

HOW_TO_GET_IN = ("This is the Rovester demo. It opens from a guest link, which works once. Go "
                 "back to the page that sent you here and follow it again.")


def enabled():
    return os.environ.get("ROVESTER_DEMO", "").strip().lower() == "true"


def key():
    return os.environ.get(KEY_VAR, "")


def _unpadded(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def sign(secret: str, exp: int, nonce: str) -> str:
    """A guest token, as the linking site makes it (for tests and local runs)."""
    payload = _unpadded(json.dumps({"exp": exp, "nonce": nonce}, separators=(",", ":")).encode())
    sig = hmac.new(secret.encode(), payload.encode(), hashlib.sha256).digest()
    return f"{payload}.{_unpadded(sig)}"


class Links:
    """Checks guest links; remembers used nonces until they'd have expired anyway."""

    def __init__(self, secret: str, now=time.time):
        self.secret, self.now = secret, now
        self.used: dict[str, int] = {}
        self.lock = threading.Lock()

    def open(self, token: str) -> bool:
        """True, once, for a link signed with the key and not expired."""
        if not self.secret:
            return False
        try:
            payload, sig = token.split(".")
            want = hmac.new(self.secret.encode(), payload.encode("ascii"), hashlib.sha256).digest()
            if not hmac.compare_digest(_unpadded(want), sig):
                return False
            data = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
            exp, nonce = data["exp"], data["nonce"]
        except (ValueError, KeyError, TypeError, UnicodeError):
            return False
        now = int(self.now())
        if not (isinstance(exp, int) and isinstance(nonce, str) and nonce) or exp + SKEW < now:
            return False
        with self.lock:
            self.used = {n: e for n, e in self.used.items() if e + SKEW >= now}
            if nonce in self.used:
                return False
            self.used[nonce] = exp
        return True


def new_visitor(database, seed_path=SEED) -> str:
    """A new user (who can't sign in with a password), seeded with the canned plan and places."""
    user = f"visitor@{secrets.token_hex(6)}.demo"
    db.save_user(database, user, accounts.hash_password(secrets.token_urlsafe(32)))
    seed = json.loads(Path(seed_path).read_text())

    def add(places, parent_id=None):
        for p in places:
            pid = db.add_place(database, user, {**p, "parent_id": parent_id})
            for v in p.get("visits", []):
                db.add_visit(database, user, pid, v)
            add(p.get("places", []), pid)

    add(seed["places"])
    for plan in seed["plans"]:
        db.import_plan(database, user, plan)
    return user

"""Sign-in, as in gnfj and pnis: users with scrypt password hashes (the same format, so a user's
hash from either works here) and sessions in a cookie, of which only the token's SHA-256 is
stored. No self-registration: users are added with `app.py adduser`."""

import hashlib
import hmac
import os
import secrets

MIN_PASSWORD = 4
SESSION_COOKIE = "places_session"
SESSION_TTL = 30 * 86400
_SCRYPT = {"n": 2**14, "r": 8, "p": 1}


def normalize_username(s: str) -> str:
    """Lower-cased user name (an email or anything else), or "" if blank or too long."""
    s = s.strip().lower()
    return s if len(s) <= 254 else ""


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    return f"scrypt${salt.hex()}${hashlib.scrypt(password.encode(), salt=salt, **_SCRYPT).hex()}"


def check_password(password: str, stored: str) -> bool:
    algo, _, rest = stored.partition("$")
    salt, _, digest = rest.partition("$")
    if algo != "scrypt" or not digest:
        return False
    got = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), **_SCRYPT).hex()
    return hmac.compare_digest(got, digest)


# Checked when the user is unknown, so a miss costs the same time as a wrong password.
_DUMMY_HASH = hash_password("")


def password_ok(password: str, stored: str | None) -> bool:
    ok = check_password(password, stored or _DUMMY_HASH)
    return ok and stored is not None


def new_token() -> str:
    return secrets.token_urlsafe(32)


def digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()

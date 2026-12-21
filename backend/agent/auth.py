"""Auth primitives — bcrypt password hashing + JWT issue/verify.

Pure functions only. No DB lookups, no FastAPI deps. The ``server.py``
module composes these with ``db.py`` to enforce auth on routes.

Used in per-user fabric variant; the single-fabric variant ignores auth.
"""

from __future__ import annotations

import datetime as _dt
from dataclasses import dataclass
from typing import Any

import bcrypt
import jwt

# ── Password hashing ────────────────────────────────────────────────


def hash_password(plain: str, *, rounds: int = 12) -> str:
    """Bcrypt hash a plain-text password. Returns a UTF-8 string."""
    if not plain:
        raise ValueError("password must be non-empty")
    salt = bcrypt.gensalt(rounds=rounds)
    return bcrypt.hashpw(plain.encode("utf-8"), salt).decode("utf-8")


def verify_password(plain: str, hashed: str) -> bool:
    """Constant-time check. Returns False on any decoding error."""
    if not plain or not hashed:
        return False
    try:
        return bcrypt.checkpw(plain.encode("utf-8"), hashed.encode("utf-8"))
    except (ValueError, TypeError):
        return False


# ── JWT ─────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class TokenClaims:
    user_id: str
    email: str
    issued_at: int
    expires_at: int
    #: The seat the caller chose to act in. Only a choice: every request checks
    #: it against current holdership, so a token outliving a holding grants nothing.
    seat_id: str | None = None


def create_token(
    user_id: str, email: str, *, secret: str, ttl_hours: int = 72,
    seat_id: str | None = None,
) -> str:
    """Issue a JWT. ``secret`` must come from settings, never hard-coded."""
    if not secret:
        raise ValueError("JWT secret must be non-empty")
    now = _dt.datetime.now(tz=_dt.UTC)
    exp = now + _dt.timedelta(hours=ttl_hours)
    payload: dict[str, Any] = {
        "sub": user_id,
        "email": email,
        "iat": int(now.timestamp()),
        "exp": int(exp.timestamp()),
    }
    if seat_id is not None:
        payload["seat"] = seat_id
    return jwt.encode(payload, secret, algorithm="HS256")


def decode_token(token: str, *, secret: str) -> TokenClaims | None:
    """Return claims if valid, None on any failure (expired, bad sig, malformed)."""
    if not token or not secret:
        return None
    try:
        payload = jwt.decode(token, secret, algorithms=["HS256"])
    except jwt.PyJWTError:
        return None
    try:
        return TokenClaims(
            user_id=str(payload["sub"]),
            email=str(payload["email"]),
            issued_at=int(payload["iat"]),
            expires_at=int(payload["exp"]),
            seat_id=None if payload.get("seat") is None else str(payload["seat"]),
        )
    except (KeyError, ValueError, TypeError):
        return None

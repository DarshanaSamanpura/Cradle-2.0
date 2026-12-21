"""Auth endpoints — /api/register, /api/login, /api/me, /api/me/invitation.

DERIVED FROM AGENT.md §8 (Interfaces). Both fabric variants share this
module, as two separate static routers picked by fabric mode:
- single:   /api/register and /api/login are absent (auth not enforced);
            /api/me returns the shared-fabric identity, no token required.
- per-user: /api/register, /api/login enabled; /api/me requires a JWT.

Handlers are top-level functions decorated onto module-level routers (not
closures nested in a factory) so each is independently complexity-checked
and so route existence can still differ per fabric mode — `create_router`
just picks which pre-built router to mount.

``_require_user`` also backs the per-user auth check in ``agui_routes.py``
(imported from here) — keep the name as-is: `backend/scripts/audit_hardening.py`
Task 5 and `docs/protocols/HARDENING-TASKS.md` key off the literal string `_require_user`
to detect that a route is auth-protected. Likewise keep the ``@<router>.<verb>(...)``
decorator form for every route (not ``add_api_route``) — Task 5's route
detection regex only matches decorator syntax.
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel

from agent import auth, db, fabric
from agent.authz import tenancy
from agent.authz.schema import ensure_principal
from agent.db import DbConn
from agent.routes.dependencies import SeedFn, get_db_conn, get_seed_fn, get_settings
from agent.settings import Settings

log = logging.getLogger(__name__)


class RegisterRequest(BaseModel):
    email: str
    password: str


class LoginRequest(BaseModel):
    email: str
    password: str


def _require_user(settings: Settings, authorization: str | None) -> auth.TokenClaims:
    """Extract and verify the JWT from the Authorization header.

    Raises 401 on any failure. Used by this module's own per-user endpoints,
    and imported by other route modules (e.g. agui_routes) that also need
    authentication.
    """
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="missing or malformed token")
    token = authorization[len("Bearer ") :]
    claims = auth.decode_token(token, secret=settings.jwt_secret)
    if claims is None:
        raise HTTPException(status_code=401, detail="invalid or expired token")
    return claims


# ── Per-user variant ────────────────────────────────────────────────

per_user_router = APIRouter()


@per_user_router.post("/api/register", status_code=201)
def register(
    req: RegisterRequest,
    settings: Settings = Depends(get_settings),  # noqa: B008 — FastAPI DI, not a real call
    seed: SeedFn = Depends(get_seed_fn),  # noqa: B008 — FastAPI DI, not a real call
    conn: DbConn = Depends(get_db_conn),  # noqa: B008 — FastAPI DI, not a real call
) -> dict[str, Any]:
    if db.get_user_by_email(conn, req.email) is not None:
        raise HTTPException(status_code=409, detail="email already registered")
    hashed = auth.hash_password(req.password, rounds=settings.bcrypt_rounds)
    user = db.create_user(conn, req.email, hashed)
    # The authorization identity for this human. Shares the user's id rather than
    # joining by foreign key — see agent/authz/schema.py for why. It joins an
    # inviting tenant only once the application has verified the email.
    ensure_principal(conn, user.id, kind="human")
    tenancy.join_invited(conn, user.id, user.email)

    try:
        seed(settings, user_id=user.id)
    except Exception:
        # Same pooled connection as the insert, where the old sqlite version
        # opened a second one. create_user() committed, so the row is really
        # there and really needs deleting.
        log.exception("fabric seeding failed for new user %s; rolling back", user.id)
        db.delete_user(conn, user.id)
        raise HTTPException(
            status_code=503,
            detail="failed to initialize the new account's memory fabric; please retry",
        ) from None

    token = auth.create_token(
        user.id, user.email, secret=settings.jwt_secret, ttl_hours=settings.jwt_ttl_hours
    )
    return {"user_id": user.id, "email": user.email, "token": token}


@per_user_router.post("/api/me/invitation")
def join_invited_tenant(
    authorization: str | None = Header(default=None),
    settings: Settings = Depends(get_settings),  # noqa: B008 — FastAPI DI, not a real call
    conn: DbConn = Depends(get_db_conn),  # noqa: B008 — FastAPI DI, not a real call
) -> dict[str, Any]:
    """Join the tenant that invited me, now — for the application to call right
    after it verifies the email, instead of waiting for the next sign-in."""
    claims = _require_user(settings, authorization)
    tenant = tenancy.join_invited(conn, claims.user_id, claims.email)
    if tenant is None:
        raise HTTPException(status_code=409, detail=(
            "not joined: no open invitation for this email, the email is not verified, "
            "or you already belong to a tenant or hold something"))
    return {"tenant_id": str(tenant)}


@per_user_router.post("/api/login")
def login(
    req: LoginRequest,
    settings: Settings = Depends(get_settings),  # noqa: B008 — FastAPI DI, not a real call
    seed: SeedFn = Depends(get_seed_fn),  # noqa: B008 — FastAPI DI, not a real call
    conn: DbConn = Depends(get_db_conn),  # noqa: B008 — FastAPI DI, not a real call
) -> dict[str, Any]:
    user = db.get_user_by_email(conn, req.email)
    if user is None or not auth.verify_password(req.password, user.password_hash):
        raise HTTPException(status_code=401, detail="invalid credentials")

    # Self-healing for deployments that predate the authorization framework:
    # their existing users acquire principal rows as they sign in, so the
    # feature needs no backfill and no migration.
    ensure_principal(conn, user.id, kind="human")
    # An invitation waiting for a now-verified email: fills an empty tenant only.
    tenancy.join_invited(conn, user.id, user.email)

    # Best-effort: re-ensure this returning user's fabric still exists (and
    # is seeded) in case it was deleted out-of-band on the HippoDb side.
    # Unlike register(), a failure here must never block login or touch the
    # user row — the account is real and already exists; a memory-fabric
    # hiccup is not a reason to shut someone out of their own account.
    # See AGENT.md §8.
    try:
        seed(settings, user_id=user.id)
    except Exception:
        log.exception(
            "fabric ensure/seed failed for returning user %s at login "
            "(non-fatal — login proceeds)",
            user.id,
        )

    token = auth.create_token(
        user.id, user.email, secret=settings.jwt_secret, ttl_hours=settings.jwt_ttl_hours
    )
    return {"user_id": user.id, "email": user.email, "token": token}


@per_user_router.get("/api/me")
def me_authed(
    authorization: str | None = Header(default=None),
    settings: Settings = Depends(get_settings),  # noqa: B008 — FastAPI DI, not a real call
) -> dict[str, Any]:
    claims = _require_user(settings, authorization)
    return {
        "user_id": claims.user_id,
        "email": claims.email,
        "fabric": fabric.resolve_fabric_name(settings, claims.user_id),
        "agent": settings.agent_name,
    }


# ── Single-fabric variant ───────────────────────────────────────────

single_router = APIRouter()


@single_router.get("/api/me")
def me_anon(settings: Settings = Depends(get_settings)) -> dict[str, Any]:  # noqa: B008 — FastAPI DI, not a real call
    return {
        "agent": settings.agent_name,
        "fabric": fabric.shared_fabric_name(settings),
        "fabric_strategy": "single",
    }


def create_router(settings: Settings) -> APIRouter:
    """Pick the router for this fabric mode — decided once at app-build
    time. Route bodies live above as plain top-level functions; nothing is
    defined inside this function, so it stays trivially low-complexity."""
    return per_user_router if settings.is_per_user else single_router

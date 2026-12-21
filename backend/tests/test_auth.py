"""Auth (bcrypt + JWT) tests."""

from __future__ import annotations

import datetime as _dt

import jwt as pyjwt
import pytest

from agent import auth

# ── Password hashing ────────────────────────────────────────────────


def test_hash_and_verify_round_trip() -> None:
    h = auth.hash_password("correct horse battery staple", rounds=4)
    assert auth.verify_password("correct horse battery staple", h) is True
    assert auth.verify_password("wrong", h) is False


def test_hash_password_rejects_empty() -> None:
    with pytest.raises(ValueError):
        auth.hash_password("", rounds=4)


def test_verify_password_handles_empty_inputs() -> None:
    assert auth.verify_password("", "anything") is False
    assert auth.verify_password("anything", "") is False


def test_verify_password_handles_invalid_hash() -> None:
    assert auth.verify_password("anything", "not-a-bcrypt-hash") is False


# ── JWT ─────────────────────────────────────────────────────────────


def test_create_and_decode_token_round_trip() -> None:
    token = auth.create_token("u1", "u@example.com", secret="s3cret", ttl_hours=1)
    claims = auth.decode_token(token, secret="s3cret")
    assert claims is not None
    assert claims.user_id == "u1"
    assert claims.email == "u@example.com"
    assert claims.expires_at > claims.issued_at


def test_create_token_rejects_empty_secret() -> None:
    with pytest.raises(ValueError):
        auth.create_token("u1", "e", secret="", ttl_hours=1)


def test_decode_token_returns_none_on_bad_secret() -> None:
    token = auth.create_token("u1", "u@example.com", secret="A", ttl_hours=1)
    assert auth.decode_token(token, secret="B") is None


def test_decode_token_returns_none_on_expired() -> None:
    # Hand-craft an already-expired token
    past = _dt.datetime.now(tz=_dt.UTC) - _dt.timedelta(hours=2)
    payload = {
        "sub": "u1",
        "email": "u@example.com",
        "iat": int(past.timestamp()),
        "exp": int(past.timestamp() + 60),  # expired
    }
    expired = pyjwt.encode(payload, "s3cret", algorithm="HS256")
    assert auth.decode_token(expired, secret="s3cret") is None


def test_decode_token_returns_none_on_garbage() -> None:
    assert auth.decode_token("not.a.jwt", secret="s3cret") is None
    assert auth.decode_token("", secret="s3cret") is None
    assert auth.decode_token("anything", secret="") is None


def test_decode_token_returns_none_on_missing_claims() -> None:
    payload = {"foo": "bar"}  # no sub/email/iat/exp
    bad = pyjwt.encode(payload, "s3cret", algorithm="HS256")
    assert auth.decode_token(bad, secret="s3cret") is None


def test_a_token_can_name_a_seat() -> None:
    token = auth.create_token("u1", "a@b.c", secret="s" * 32, seat_id="seat-1")
    claims = auth.decode_token(token, secret="s" * 32)
    assert claims is not None and claims.seat_id == "seat-1"


def test_a_token_without_a_seat_names_none() -> None:
    claims = auth.decode_token(auth.create_token("u1", "a@b.c", secret="s" * 32),
                               secret="s" * 32)
    assert claims is not None and claims.seat_id is None

"""Tests for agent/events/correlation.py and its HTTP middleware."""

from __future__ import annotations

from fastapi.testclient import TestClient

from agent.events import correlation


def test_a_scope_starts_an_id_and_ends_it() -> None:
    assert correlation.current() is None
    with correlation.scope() as cid:
        assert correlation.current() == cid
    assert correlation.current() is None


def test_a_nested_scope_joins_the_outer_one() -> None:
    with correlation.scope() as outer, correlation.scope() as inner:
        assert inner == outer


def test_a_well_formed_requested_id_is_adopted() -> None:
    with correlation.scope("req-123") as cid:
        assert cid == "req-123"


def test_a_malformed_requested_id_is_replaced() -> None:
    """It lands in every audit row, so it is kept to a shape that carries nothing else."""
    with correlation.scope("x" * 65) as too_long:
        assert too_long != "x" * 65
    with correlation.scope("bad id; drop table") as cid:
        assert correlation.acceptable(cid)


def test_each_request_gets_an_id_echoed_back(client: TestClient) -> None:
    first = client.get("/api/health").headers["x-request-id"]
    second = client.get("/api/health").headers["x-request-id"]
    assert correlation.acceptable(first) and first != second


def test_an_inbound_request_id_is_kept_end_to_end(client: TestClient) -> None:
    response = client.get("/api/health", headers={"X-Request-ID": "gateway-42"})
    assert response.headers["x-request-id"] == "gateway-42"


def test_an_unacceptable_inbound_id_is_replaced(client: TestClient) -> None:
    response = client.get("/api/health", headers={"X-Request-ID": "has spaces"})
    assert response.headers["x-request-id"] != "has spaces"

"""The query parameters every paged list takes (``agent/paging.py``).

Private: its name starts ``_``, so route discovery skips it.
"""

from __future__ import annotations

from fastapi import Query

from agent.paging import DEFAULT_LIMIT, MAX_LIMIT, PageRequest


def page_params(
    limit: int = Query(DEFAULT_LIMIT, ge=1, le=MAX_LIMIT),
    cursor: str | None = Query(None, max_length=2048),
) -> PageRequest:
    """``?limit=`` and ``?cursor=``, as a ``PageRequest``."""
    return PageRequest(limit=limit, cursor=cursor or None)

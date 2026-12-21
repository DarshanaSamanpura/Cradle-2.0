"""One module per API domain. See backend/CLAUDE.md → Folder structure.

Each module exposes ``create_router(...)`` returning an ``APIRouter``.
``agent/server.py`` imports these and calls ``app.include_router(...)`` —
it never defines a route body inline.
"""

from __future__ import annotations

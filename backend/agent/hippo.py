"""HippoDb clients, opened with the engine's API key (CRADLE-DECISIONS.md #109).

The hosted engine refuses a call without a key. `hippodb-agent-sdk==1.3.0`'s
`HippoClient(base_url, fabric)` takes none, so every HippoDb client Cradle opens
comes from here and carries `HIPPODB_API_KEY` when it is set — the session's,
the `teach_corrections` job's and seeding's. With no key nothing is added, and a
local engine works as before. SDK 2.0.0 takes `api_key` itself, as the same
`Authorization: Bearer` header; once the pin moves there, pass it and drop the
header below (`docs/protocols/SDK-LINKAGE.md` #6).
"""

from __future__ import annotations

from typing import Any


def open_client(base_url: str, fabric: str, api_key: str = "") -> Any:
    """A HippoDb client for one fabric, sending `api_key` when there is one."""
    from hippodb_agent.memory.client import HippoClient

    client = HippoClient(base_url=base_url, fabric=fabric)
    if api_key:
        # The SDK has no key parameter on 1.3.0; its httpx client is private
        # (`_client`), but it is the only place a header can go. Never logged:
        # the SDK's request hook logs the method, URL and body, not headers.
        client._client.headers["Authorization"] = f"Bearer {api_key}"
    return client


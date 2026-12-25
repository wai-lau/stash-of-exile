"""The one way sox opens an HTTP client."""

from __future__ import annotations

import httpx

READ_S = 30.0
# Spent per ADDRESS, not per request: a host's IPv6 address is tried first,
# and where nothing answers there the whole timeout passes before IPv4 gets
# its turn. At 30 s that held a watch session's startup for half a minute
# (live, 2026-12-25: poe2scout from WSL). A live route connects in well under
# a second.
CONNECT_S = 3.0


def http_client() -> httpx.Client:
    return httpx.Client(timeout=httpx.Timeout(READ_S, connect=CONNECT_S))

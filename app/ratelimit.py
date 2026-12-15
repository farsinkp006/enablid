"""Small in-memory limiter for login / sign-up attempts.

Per server instance only (serverless instances each keep their own counters),
which still slows down password guessing considerably. Use a shared store such
as Redis if stronger guarantees are needed.
"""
from __future__ import annotations

import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request

_hits: dict[str, deque] = defaultdict(deque)


def client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for", "")
    return fwd.split(",")[0].strip() if fwd else (request.client.host if request.client else "unknown")


def check(key: str, limit: int, window_s: int) -> None:
    now = time.monotonic()
    q = _hits[key]
    while q and now - q[0] > window_s:
        q.popleft()
    if len(q) >= limit:
        raise HTTPException(429, "Too many attempts. Please wait a few minutes and try again.")
    q.append(now)
    if len(_hits) > 50_000:  # keep memory bounded
        _hits.clear()

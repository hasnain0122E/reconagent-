"""Live progress per invoice for the SSE route. In memory: one API instance is enough here."""

import asyncio
import uuid
from collections import defaultdict
from collections.abc import AsyncIterator
from typing import Any

# A stream ends after one of these: the run is paused for a person or has finished.
FINAL = {"waiting", "done", "failed"}
HEARTBEAT_SECONDS = 15.0

_subscribers: dict[uuid.UUID, set[asyncio.Queue[dict[str, Any]]]] = defaultdict(set)


def publish(invoice_id: uuid.UUID, step: str, status: str, message: str = "") -> None:
    event = {"step": step, "status": status, "message": message}
    for queue in _subscribers.get(invoice_id, ()):
        queue.put_nowait(event)


async def subscribe(invoice_id: uuid.UUID) -> AsyncIterator[dict[str, Any] | None]:
    """Events as they happen; None every 15 seconds without one, to keep the connection open."""
    queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
    _subscribers[invoice_id].add(queue)
    try:
        while True:
            try:
                event = await asyncio.wait_for(queue.get(), HEARTBEAT_SECONDS)
            except TimeoutError:
                yield None
                continue
            yield event
            if event["status"] in FINAL:
                return
    finally:
        _subscribers[invoice_id].discard(queue)
        if not _subscribers[invoice_id]:
            del _subscribers[invoice_id]

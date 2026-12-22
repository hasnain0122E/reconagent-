"""Start and resume invoice graphs. One compiled graph per process, set at startup."""

import asyncio
import logging
import uuid
from collections import Counter, defaultdict
from collections.abc import Awaitable, Callable
from typing import Any

from fastapi import BackgroundTasks
from langgraph.errors import GraphRecursionError
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Command

from app.graphs import events

logger = logging.getLogger(__name__)
RECURSION_LIMIT = 40  # a backstop behind the 15-step cap (G-14)

_graph: CompiledStateGraph | None = None
_locks: defaultdict[str, asyncio.Lock] = defaultdict(asyncio.Lock)
_queued: Counter[str] = Counter()  # runs accepted by an API call that have not finished yet


class GraphNotReady(Exception):
    pass


def set_graph(graph: CompiledStateGraph | None) -> None:
    global _graph
    _graph = graph


def get_graph() -> CompiledStateGraph:
    if _graph is None:
        raise GraphNotReady("The invoice graph is not running")
    return _graph


def config(invoice_id: uuid.UUID) -> dict[str, Any]:
    return {"configurable": {"thread_id": str(invoice_id)}, "recursion_limit": RECURSION_LIMIT}


async def pending_action(invoice_id: uuid.UUID) -> dict[str, Any] | None:
    """What the graph is waiting for (the interrupt value), or None if it is not waiting."""
    state = await get_graph().aget_state(config(invoice_id))
    for task in state.tasks:
        for waiting in task.interrupts:
            return waiting.value
    return None


async def is_running(invoice_id: uuid.UUID) -> bool:
    """True while a step is in progress or queued; then no new run may start."""
    key = str(invoice_id)
    return _queued[key] > 0 or _locks[key].locked()


def schedule(
    background: BackgroundTasks,
    run: Callable[..., Awaitable[None]],
    invoice_id: uuid.UUID,
    *args: Any,
) -> None:
    """Run after the response is sent. The invoice counts as busy from now on, so a page
    opened before the run starts already knows to wait for it."""
    key = str(invoice_id)
    _queued[key] += 1

    async def task() -> None:
        try:
            await run(invoice_id, *args)
        finally:
            _queued[key] -= 1
            if _queued[key] <= 0:
                del _queued[key]

    background.add_task(task)


async def _run(invoice_id: uuid.UUID, payload: Any) -> None:
    """One run at a time per invoice. Errors are logged; nodes already fail safe to a person."""
    async with _locks[str(invoice_id)]:
        try:
            await get_graph().ainvoke(payload, config(invoice_id))
        except GraphRecursionError:
            logger.error("Invoice %s hit the recursion limit", invoice_id)
            from app.graphs.invoice_graph import fail_safe  # avoids an import cycle

            await fail_safe(invoice_id, "STEP_LIMIT", "Too many automatic steps")
        except Exception:
            logger.exception("Invoice graph failed for %s", invoice_id)
            events.publish(invoice_id, "graph", "failed", "Processing stopped")


async def start_invoice(invoice_id: uuid.UUID, user_id: uuid.UUID) -> None:
    await _run(
        invoice_id, {"invoice_id": str(invoice_id), "user_id": str(user_id), "step_count": 0}
    )


async def restart_invoice(
    invoice_id: uuid.UUID, decision: dict[str, Any], uploader_id: uuid.UUID
) -> None:
    """A finished invoice whose data a person changed goes through the checks again."""
    payload = {
        "invoice_id": str(invoice_id),
        "user_id": str(uploader_id),
        "restart": True,
        "human_decision": decision,
    }
    await _run(invoice_id, payload | {"step_count": 0, "tokens_used": 0})


async def resume_invoice(invoice_id: uuid.UUID, decision: dict[str, Any]) -> None:
    await _run(invoice_id, Command(resume=decision))


# Statuses an invoice can have while the graph is still working on it.
IN_PROGRESS = ("RECEIVED", "EXTRACTED", "MATCHED", "EXCEPTION")
RECOVER_LIMIT = 200


async def recover() -> int:
    """After a restart, continue runs that were stopped between steps. Paused ones keep waiting.

    A stopped run repeats the step it was in; steps are written to be safe to repeat (G-12).
    """
    from sqlalchemy import select  # local: invoice_graph imports this module

    from app.graphs import invoice_graph
    from app.models import Invoice

    # The graph's own session scope, so a test that swaps it sees the same data.
    async with invoice_graph.session_scope() as session:
        rows = await session.execute(
            select(Invoice.id, Invoice.status, Invoice.uploaded_by)
            .where(Invoice.status.in_(IN_PROGRESS))
            .order_by(Invoice.created_at)
            .limit(RECOVER_LIMIT)
        )
        candidates = rows.all()
    recovered = 0
    for invoice_id, status, uploaded_by in candidates:
        state = await get_graph().aget_state(config(invoice_id))
        if any(task.interrupts for task in state.tasks):
            continue
        if state.next:
            await _run(invoice_id, None)
        elif not state.values and status == "RECEIVED" and uploaded_by:
            await start_invoice(invoice_id, uploaded_by)
        else:
            continue
        recovered += 1
    if recovered:
        logger.warning("Continued %d invoice runs that a restart had stopped", recovered)
    return recovered

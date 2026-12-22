"""Start and resume reconcile graphs, one run at a time per statement."""

import asyncio
import logging
import uuid
from collections import Counter, defaultdict
from typing import Any

from fastapi import BackgroundTasks
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Command

logger = logging.getLogger(__name__)
RECURSION_LIMIT = 200  # each decision is one step; a statement can have many suggested lines
RECOVER_LIMIT = 50

_graph: CompiledStateGraph | None = None
_locks: defaultdict[str, asyncio.Lock] = defaultdict(asyncio.Lock)
_queued: Counter[str] = Counter()


class GraphNotReady(Exception):
    pass


def set_graph(graph: CompiledStateGraph | None) -> None:
    global _graph
    _graph = graph


def get_graph() -> CompiledStateGraph:
    if _graph is None:
        raise GraphNotReady("The reconcile graph is not running")
    return _graph


def thread_id(statement_id: uuid.UUID) -> str:
    return f"bank-{statement_id}"


def config(statement_id: uuid.UUID) -> dict[str, Any]:
    return {
        "configurable": {"thread_id": thread_id(statement_id)},
        "recursion_limit": RECURSION_LIMIT,
    }


async def is_running(statement_id: uuid.UUID) -> bool:
    key = thread_id(statement_id)
    return _queued[key] > 0 or _locks[key].locked()


async def is_waiting(statement_id: uuid.UUID) -> bool:
    """True when the graph is paused for a person's decision on a suggested line."""
    state = await get_graph().aget_state(config(statement_id))
    return any(task.interrupts for task in state.tasks)


async def _run(statement_id: uuid.UUID, payload: Any) -> None:
    async with _locks[thread_id(statement_id)]:
        try:
            await get_graph().ainvoke(payload, config(statement_id))
        except Exception:
            logger.exception("Reconcile graph failed for statement %s", statement_id)


async def start(statement_id: uuid.UUID, user_id: uuid.UUID) -> None:
    await _run(statement_id, {"statement_id": str(statement_id), "user_id": str(user_id)})


def schedule_start(
    background: BackgroundTasks, statement_id: uuid.UUID, user_id: uuid.UUID
) -> None:
    """Run after the response; the statement counts as busy from now on."""
    key = thread_id(statement_id)
    _queued[key] += 1

    async def task() -> None:
        try:
            await start(statement_id, user_id)
        finally:
            _queued[key] -= 1
            if _queued[key] <= 0:
                del _queued[key]

    background.add_task(task)


async def resume(statement_id: uuid.UUID, decision: dict[str, Any]) -> None:
    """A person's decision on one line. Runs before the API answers: no model is called."""
    await _run(statement_id, Command(resume=decision))


async def recover() -> int:
    """After a restart, continue statements stopped between steps. Paused ones keep waiting."""
    from sqlalchemy import select  # local: keeps this module light for the graph

    from app.graphs import reconcile_graph
    from app.models import BankStatement

    async with reconcile_graph.session_scope() as session:
        rows = await session.execute(
            select(BankStatement.id, BankStatement.uploaded_by)
            .order_by(BankStatement.created_at.desc())
            .limit(RECOVER_LIMIT)
        )
        statements = rows.all()
    recovered = 0
    for statement_id, uploaded_by in statements:
        state = await get_graph().aget_state(config(statement_id))
        if any(task.interrupts for task in state.tasks):
            continue
        if state.next:
            await _run(statement_id, None)
        elif not state.values and uploaded_by:  # imported, but the run never started
            await start(statement_id, uploaded_by)
        else:
            continue
        recovered += 1
    if recovered:
        logger.warning("Continued %d bank statement runs that a restart had stopped", recovered)
    return recovered

"""Bank reconciliation graph (spec 07), one thread per statement: `bank-<statement_id>`.

code_match -> ai_suggest (only for leftover lines with candidates) -> await_confirmation.
await_confirmation pauses with interrupt(); each confirm or reject call resumes it for one line
(G-11), and it pauses again while suggestions are left.
"""

import logging
import operator
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from decimal import Decimal
from typing import Annotated, Any, TypedDict

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.errors import GraphBubbleUp
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Command, interrupt
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.llm import AIUnavailable, TokenBudget
from app.agents.reconciliation import suggest_matches
from app.db import session_scope
from app.models import BankTransaction, User
from app.models.enums import ActorType, BankTxnStatus, Role
from app.services import audit, reconciliation
from app.services.reconciliation import BankDecision, MatchRefused
from app.tools.bank_tools import AGENT, BankToolState, candidate_invoices
from app.tools.context import LoopDetected, ToolContext

logger = logging.getLogger(__name__)


class ReconcileState(TypedDict, total=False):
    statement_id: str
    user_id: str  # who imported it; the assistant's tools run with this user's role (G-10)
    tokens_used: int
    cost_usd: str
    errors: Annotated[list[str], operator.add]


@dataclass
class Step:
    session: AsyncSession
    state: ReconcileState
    statement_id: uuid.UUID
    budget: TokenBudget


NodeFn = Callable[[Step], Awaitable[Command]]


def _node(name: str) -> Callable[[NodeFn], Callable[[ReconcileState], Awaitable[Command]]]:
    """A session per step, committed before a pause. A failed step leaves the lines as they are
    (unmatched or suggested): a person can still see and handle every one of them."""

    def wrap(fn: NodeFn) -> Callable[[ReconcileState], Awaitable[Command]]:
        async def run(state: ReconcileState) -> Command:
            statement_id = uuid.UUID(state["statement_id"])
            budget = TokenBudget(
                used=state.get("tokens_used", 0), cost=Decimal(state.get("cost_usd", "0"))
            )
            try:
                async with session_scope() as session:
                    try:
                        command = await fn(Step(session, state, statement_id, budget))
                        await session.commit()
                    except GraphBubbleUp:  # a pause: keep what was done before it
                        await session.commit()
                        raise
                    except BaseException:
                        await session.rollback()
                        raise
            except GraphBubbleUp:
                raise
            except Exception:
                logger.exception("Step %s failed for bank statement %s", name, statement_id)
                return Command(goto=END, update={"errors": [f"{name} failed"]})
            usage = {"tokens_used": budget.used, "cost_usd": str(budget.cost)}
            return Command(goto=command.goto, update=usage | (command.update or {}))

        run.__name__, run.__doc__ = fn.__name__, fn.__doc__
        return run

    return wrap


@_node("code_match")
async def code_match(step: Step) -> Command:
    """R-32, R-33: exact rules only. A unique amount + reference is matched; the rest suggested."""
    counts = await reconciliation.code_pass(step.session, step.statement_id)
    await audit.log(
        step.session,
        ActorType.SYSTEM,
        None,
        "bank_statement",
        step.statement_id,
        "bank.code_pass",
        after=counts,
    )
    return Command(goto="ai_suggest" if counts["unmatched"] else "await_confirmation")


async def _leftovers(step: Step, context: ToolContext) -> list[dict[str, Any]]:
    """Unmatched debits that have at least one candidate. No candidates, no model call."""
    txns = await step.session.scalars(
        select(BankTransaction).where(
            BankTransaction.statement_id == step.statement_id,
            BankTransaction.status == BankTxnStatus.UNMATCHED,
            BankTransaction.suggestion.is_(None),
            BankTransaction.amount < 0,
        )
    )
    lines = []
    for txn in txns.all():
        if await candidate_invoices(context, txn):
            lines.append(
                {
                    "bank_txn_id": str(txn.id),
                    "date": txn.txn_date,
                    "amount": str(txn.amount),
                    "reference": txn.reference,
                    "counterparty": txn.counterparty,
                }
            )
    return lines


@_node("ai_suggest")
async def ai_suggest(step: Step) -> Command:
    user = await step.session.get(User, uuid.UUID(step.state["user_id"]))
    role = user.role if user and user.is_active else Role.CLERK
    context = ToolContext(step.session, user.id if user else uuid.UUID(int=0), role, AGENT)
    lines = await _leftovers(step, context)
    if not lines:
        return Command(goto="await_confirmation")
    tools = BankToolState(step.statement_id)
    try:
        await suggest_matches(step.session, context, tools, lines, step.budget)
    except (AIUnavailable, LoopDetected) as exc:  # the lines stay unmatched for a person
        await step.session.rollback()
        await audit.log(
            step.session,
            ActorType.AGENT,
            AGENT,
            "bank_statement",
            step.statement_id,
            "agent.stopped",
            after={"why": str(exc)},
        )
        return Command(goto="await_confirmation", update={"errors": [str(exc)]})
    return Command(goto="await_confirmation", update={"errors": tools.refused})


@_node("await_confirmation")
async def await_confirmation(step: Step) -> Command:
    waiting = await reconciliation.suggested_ids(step.session, step.statement_id)
    if not waiting:
        return Command(goto=END)
    value = interrupt({"type": "bank_confirmation", "suggested": [str(i) for i in waiting]})
    decision = BankDecision.from_value(value)
    try:
        await reconciliation.apply_decision(step.session, step.statement_id, decision)
    except MatchRefused as exc:  # things changed since the request was checked
        return Command(goto="await_confirmation", update={"errors": [str(exc)]})
    return Command(goto="await_confirmation")


NODES: dict[str, tuple[Callable[..., Any], tuple[str, ...]]] = {
    "code_match": (code_match, ("ai_suggest", "await_confirmation")),
    "ai_suggest": (ai_suggest, ("await_confirmation",)),
    "await_confirmation": (await_confirmation, ("await_confirmation", END)),
}


def build_graph(checkpointer: BaseCheckpointSaver) -> CompiledStateGraph:
    graph = StateGraph(ReconcileState)
    for name, (fn, destinations) in NODES.items():
        graph.add_node(name, fn, destinations=destinations)
    graph.add_edge(START, "code_match")
    return graph.compile(checkpointer=checkpointer)

"""Reconciliation Assistant: proposes matches for lines code could not match (spec 07).

Small model. Its proposals go through the same code check as any match and become `suggested`
at most; a person confirms (R-35). It never sees more than the leftover lines (G-09).
"""

import json
import uuid

from langchain.agents import create_agent
from langchain.agents.middleware import ModelCallLimitMiddleware, ToolCallLimitMiddleware
from langchain.agents.structured_output import ToolStrategy
from langchain_core.messages import HumanMessage
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.extraction import as_data
from app.agents.llm import TokenBudget, agent_run, load_prompt
from app.tools.bank_tools import AGENT, BankToolState, propose_payment_match, reconciliation_tools
from app.tools.context import LoopDetected, ToolContext

MAX_LINES = 10  # leftover lines per run; the rest wait for a person
MAX_MODEL_CALLS = 12


class MatchSuggestion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    bank_txn_id: uuid.UUID
    invoice_ids: list[uuid.UUID] = Field(min_length=1, max_length=6)
    reason: str = Field(max_length=500)


class MatchSuggestions(BaseModel):
    """The matches proposed, each already sent with propose_payment_match."""

    model_config = ConfigDict(extra="forbid")

    items: list[MatchSuggestion]


async def suggest_matches(
    session: AsyncSession,
    context: ToolContext,
    state: BankToolState,
    lines: list[dict],
    budget: TokenBudget,
) -> MatchSuggestions | None:
    """Ask the assistant about these lines. Its final list is checked by code like its calls."""
    lines = lines[:MAX_LINES]
    request = "Bank lines our rules could not match:\n" + as_data(
        json.dumps({"lines": lines}, default=str, indent=1)
    )
    async with agent_run(session, AGENT, "small", budget, graph="reconcile") as call:
        agent = create_agent(
            call.model,
            reconciliation_tools(context, state),
            system_prompt=load_prompt("reconciliation"),
            response_format=ToolStrategy(MatchSuggestions),
            middleware=[
                ToolCallLimitMiddleware(run_limit=2 * len(lines) + 1),  # + the final answer
                ModelCallLimitMiddleware(run_limit=MAX_MODEL_CALLS),
            ],
        )
        result = await agent.ainvoke({"messages": [HumanMessage(request)]}, config=call.config)
    answer: MatchSuggestions | None = result.get("structured_response")
    # A suggestion only in the final answer goes through the same check as a tool call.
    for item in answer.items if answer else []:
        if item.bank_txn_id in state.accepted:
            continue
        try:
            async with context.lock:
                await propose_payment_match(
                    context, state, item.bank_txn_id, item.invoice_ids, item.reason
                )
        except LoopDetected:  # the same proposal was already checked (and refused)
            continue
    return answer

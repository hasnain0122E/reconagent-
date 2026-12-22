"""Exception Analyst: explains failed checks and suggests an action. It resolves nothing (R-23)."""

import json
import uuid
from typing import Literal

from langchain.agents import create_agent
from langchain.agents.middleware import ModelCallLimitMiddleware, ToolCallLimitMiddleware
from langchain.agents.structured_output import ToolStrategy
from langchain_core.messages import HumanMessage
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.extraction import as_data
from app.agents.llm import TokenBudget, agent_run, load_prompt
from app.guardrails.grounding import ungrounded
from app.schemas.matching import ReasonCode
from app.tools.context import ToolContext
from app.tools.po_tools import analyst_tools

AGENT = "exception_analyst"
MAX_TOOL_CALLS = 3  # G-14
MAX_MODEL_CALLS = 6
MAX_ATTEMPTS = 2  # G-06: regenerate once


class ReasonExplanation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason_code: ReasonCode
    explanation: str = Field(max_length=1200)
    suggested_action: Literal["fix_data", "accept", "dispute", "reject"]


class ExceptionAnalysis(BaseModel):
    """Explanations for the failed checks of one invoice."""

    model_config = ConfigDict(extra="forbid")

    items: list[ReasonExplanation]


def _ungrounded(analysis: ExceptionAnalysis, sources: list) -> list[str]:
    text = "\n".join(item.explanation for item in analysis.items)
    return ungrounded(text, sources)


async def analyze_exception(
    session: AsyncSession,
    context: ToolContext,
    invoice_id: uuid.UUID,
    vendor_id: uuid.UUID | None,
    facts: list[dict],
    budget: TokenBudget,
) -> tuple[ExceptionAnalysis | None, list]:
    """The analysis and everything it may cite, or None when no grounded analysis came back."""
    request = "Explain these failed checks.\n" + as_data(
        json.dumps({"facts": facts}, default=str, indent=1)
    )
    note = ""
    for _ in range(MAX_ATTEMPTS):
        context.calls.clear()
        async with agent_run(session, AGENT, "main", budget, invoice_id, graph="invoice") as call:
            agent = create_agent(
                call.model,
                analyst_tools(context, vendor_id, invoice_id),
                system_prompt=load_prompt("exception_analyst"),
                response_format=ToolStrategy(ExceptionAnalysis),
                middleware=[
                    ToolCallLimitMiddleware(run_limit=MAX_TOOL_CALLS),
                    ModelCallLimitMiddleware(run_limit=MAX_MODEL_CALLS),
                ],
            )
            state = await agent.ainvoke(
                {"messages": [HumanMessage(request + note)]}, config=call.config
            )
        analysis = state.get("structured_response")
        sources = [facts, *context.results]
        if analysis is None:
            note = "\nAnswer with the ExceptionAnalysis tool."
            continue
        missing = _ungrounded(analysis, sources)
        if not missing:
            return analysis, sources
        note = (
            f"\nYour last answer used numbers that are in no fact or tool result: "
            f"{', '.join(missing)}. Use only numbers copied from them."
        )
    return None, [facts, *context.results]

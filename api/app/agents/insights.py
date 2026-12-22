"""Insights Agent (spec 08): answers AP questions from read-only report tools only (R-37).

Code, not the model, decides what is shown: the sources are the tool calls that really ran
(R-38), and an answer with a number no tool returned is replaced by "I couldn't verify that
answer" plus the raw rows of the last tool (G-06).
"""

import json
import logging
from datetime import date
from typing import Any

from langchain.agents import create_agent
from langchain.agents.middleware import ModelCallLimitMiddleware, ToolCallLimitMiddleware
from langchain.agents.structured_output import ToolStrategy
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.llm import TokenBudget, agent_run, load_prompt, with_max_tokens
from app.guardrails.grounding import ungrounded
from app.tools.context import LoopDetected, ToolContext
from app.tools.report_tools import AGENT, ReportRun, report_tools

MAX_TOOL_CALLS = 4  # G-14
MAX_MODEL_CALLS = 8
MAX_ATTEMPTS = 2  # G-05: retry once
MAX_OUTPUT_TOKENS = 1_000  # a short answer and at most 20 rows; fits Groq's per-minute output limit
TABLE_ROWS = 20
NOT_VERIFIED = "I couldn't verify that answer. Here is the data the report tools returned."
NO_ANSWER = "I couldn't answer that. Try asking about invoices, exceptions, vendors or aging."

Cell = str | int | float | bool | None
logger = logging.getLogger(__name__)


class InsightDraft(BaseModel):
    """What the model writes."""

    model_config = ConfigDict(extra="forbid")

    answer_text: str = Field(max_length=2000)
    table: list[dict[str, Cell]] | None = Field(default=None, max_length=TABLE_ROWS)
    refused: bool = False


class SourceRef(BaseModel):
    tool: str
    args: dict[str, Any] = {}
    rows: int = 0


class InsightAnswer(BaseModel):
    """What the user sees. Sources come from code: the tool calls that actually ran."""

    answer_text: str
    table: list[dict[str, Any]] | None = None
    sources: list[SourceRef] = []
    refused: bool = False
    grounded: bool = True


def _table_text(table: list[dict[str, Any]] | None) -> str:
    return json.dumps(table or [], default=str)


def date_facts(run: ReportRun) -> str:
    """Year, month and day of today and of every date the tools were asked for, so an answer can
    say "November 2026" for a query from 2026-11-01. They are shown in Sources too."""
    days = [run.today]
    for call in run.calls:
        for value in call["args"].values():
            try:
                days.append(date.fromisoformat(str(value)))
            except ValueError:
                continue
    return " ".join(f"{day.year} {day.month} {day.day}" for day in days)


def check_answer(draft: InsightDraft, context: ToolContext, run: ReportRun) -> InsightAnswer:
    """G-06 on the text and the table. A refusal has no numbers to check."""
    sources = [SourceRef(**call) for call in run.calls]
    if draft.refused:
        return InsightAnswer(answer_text=draft.answer_text, refused=True, sources=sources)
    text = f"{draft.answer_text}\n{_table_text(draft.table)}"
    if missing := ungrounded(text, [*context.results, date_facts(run)]):
        logger.warning("Insights answer not shown, numbers without a source: %s", missing)
        raw = run.last_rows[:TABLE_ROWS] or None
        return InsightAnswer(answer_text=NOT_VERIFIED, table=raw, sources=sources, grounded=False)
    return InsightAnswer(answer_text=draft.answer_text, table=draft.table, sources=sources)


async def answer_question(
    session: AsyncSession,
    context: ToolContext,
    run: ReportRun,
    question: str,
    history: list[BaseMessage],
    today: date,
) -> InsightAnswer:
    prompt = load_prompt("insights").replace("{today}", today.isoformat())
    budget = TokenBudget()
    note = ""
    for _ in range(MAX_ATTEMPTS):
        context.calls.clear()
        async with agent_run(session, AGENT, "main", budget, graph="chat") as call:
            agent = create_agent(
                with_max_tokens(call.model, MAX_OUTPUT_TOKENS),
                report_tools(context, run),
                system_prompt=prompt,
                response_format=ToolStrategy(InsightDraft),
                middleware=[
                    ToolCallLimitMiddleware(run_limit=MAX_TOOL_CALLS + 1),  # + the answer
                    ModelCallLimitMiddleware(run_limit=MAX_MODEL_CALLS),
                ],
            )
            try:
                state = await agent.ainvoke(
                    {"messages": [*history, HumanMessage(question + note)]}, config=call.config
                )
            except LoopDetected:
                state = {}
        draft: InsightDraft | None = state.get("structured_response")
        if draft is not None:
            return check_answer(draft, context, run)
        last = (state.get("messages") or [None])[-1]
        logger.warning("Insights gave no structured answer; last message: %.300r", last)
        note = "\n(Answer with the InsightDraft tool.)"
    sources = [SourceRef(**c) for c in run.calls]
    return InsightAnswer(answer_text=NO_ANSWER, sources=sources, grounded=False)


def remember(answer: InsightAnswer) -> AIMessage:
    """The answer as it goes into the next question's history."""
    return AIMessage(answer.answer_text)

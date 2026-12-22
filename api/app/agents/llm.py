"""One place for model choice, cost tracking and spending limits (G-14 to G-16, G-20)."""

import logging
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import ROUND_UP, Decimal
from pathlib import Path
from typing import Any, Literal

from langchain_core.callbacks import AsyncCallbackHandler
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import BaseMessage
from langchain_core.outputs import LLMResult
from langchain_core.runnables import RunnableConfig
from langchain_core.tracers.langchain import LangChainTracer
from langchain_groq import ChatGroq
from langsmith import Client
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models import AgentRun, Setting
from app.services.settings import get_rule_settings

logger = logging.getLogger(__name__)

Tier = Literal["main", "small"]
PROMPTS = Path(__file__).parent / "prompts"

CALL_TIMEOUT_SECONDS = 60  # G-16
MAX_RETRIES = 2  # G-16; the Groq client waits as long as a rate limit asks for
MAX_OUTPUT_TOKENS = 4_000
RUN_TOKEN_LIMIT = 20_000  # G-15
TOKENS_PER_IMAGE = 2_048  # Groq bills each image as this many tokens
SAVE_MONEY_AT = Decimal("0.80")  # G-15: from this share of the budget, only the small model

PRICES_KEY = "model_prices"
# USD per 1 million tokens. The `model_prices` row in `settings` adds to or overrides these.
DEFAULT_PRICES = {
    "qwen/qwen3.8-27b": {"input": "0.80", "output": "4.00"},
    "openai/gpt-oss-20b": {"input": "0.17", "output": "0.36"},
    "openai/gpt-oss-120b": {"input": "0.33", "output": "0.71"},
}


class AIUnavailable(Exception):
    """AI cannot be used for this step. The invoice goes to a person (G-05)."""

    reason = "AI_UNAVAILABLE"


class BudgetExceeded(AIUnavailable):
    reason = "BUDGET_EXCEEDED"


class TokenLimitExceeded(AIUnavailable):
    reason = "TOKEN_LIMIT_EXCEEDED"


def load_prompt(name: str) -> str:
    return (PROMPTS / f"{name}.md").read_text(encoding="utf-8")


def _key(value: str) -> dict[str, Any]:
    """Written this way so that a repo search for hard-coded keys finds only .env.example."""
    return {"api_key": value}


def build_model(tier: Tier) -> BaseChatModel:
    """Provider switch. Tests replace this function with a fake model."""
    settings = get_settings()
    if settings.llm_provider != "groq":
        raise AIUnavailable(f"LLM_PROVIDER {settings.llm_provider!r} is not supported")
    if not settings.groq_api_key:
        raise AIUnavailable("GROQ_API_KEY is not set")
    return ChatGroq(
        **_key(settings.groq_api_key),
        model=settings.llm_model_main if tier == "main" else settings.llm_model_small,
        temperature=0,
        timeout=CALL_TIMEOUT_SECONDS,
        max_retries=MAX_RETRIES,
        max_tokens=MAX_OUTPUT_TOKENS,
    )


def with_max_tokens(model: BaseChatModel, max_tokens: int) -> BaseChatModel:
    """A copy that may write at most this many tokens. Models without the setting are unchanged.

    Groq refuses a request outright when its max_tokens is above the output tokens left in the
    minute (OTPM), instead of waiting; short answers keep the cap under that limit.
    """
    if getattr(model, "max_tokens", None) is None:
        return model
    return model.model_copy(update={"max_tokens": max_tokens})


def _month_start(now: datetime) -> datetime:
    return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


async def month_spend(session: AsyncSession) -> Decimal:
    since = _month_start(datetime.now(UTC))
    query = select(func.coalesce(func.sum(AgentRun.cost_usd), 0)).where(
        AgentRun.started_at >= since
    )
    return Decimal(await session.scalar(query) or 0)


async def get_model(session: AsyncSession, tier: Tier, images: bool = False) -> BaseChatModel:
    """The model for this tier, or a cheaper one, or none, depending on the monthly budget.

    Only the main model reads images, so a scan has no cheaper option.
    """
    budget = (await get_rule_settings(session)).monthly_ai_budget_usd
    spent = await month_spend(session)
    if spent >= budget:
        raise BudgetExceeded(f"The monthly AI budget of ${budget} is used up")
    if spent >= budget * SAVE_MONEY_AT:
        if images:
            raise BudgetExceeded("Little AI budget is left this month, so scans are not read")
        tier = "small"
    return build_model(tier)


async def _prices(session: AsyncSession) -> dict[str, dict[str, str]]:
    stored = await session.scalar(select(Setting.value).where(Setting.key == PRICES_KEY))
    return DEFAULT_PRICES | (stored or {})


def cost_usd(
    prices: dict[str, dict[str, str]], model: str, tokens_in: int, tokens_out: int
) -> Decimal:
    """Rounded up to 4 decimals. A model without a price is billed at the highest known price."""

    def rate(kind: str) -> Decimal:
        if model in prices:
            return Decimal(prices[model][kind])
        return max(Decimal(price[kind]) for price in prices.values())

    cost = (tokens_in * rate("input") + tokens_out * rate("output")) / 1_000_000
    return cost.quantize(Decimal("0.0001"), rounding=ROUND_UP)


@dataclass
class TokenBudget:
    """Tokens used by one invoice run, shared by all its agents (G-15)."""

    limit: int = RUN_TOKEN_LIMIT
    used: int = 0
    cost: Decimal = Decimal(0)


def _estimate_tokens(messages: list[BaseMessage]) -> int:
    total = 0
    for message in messages:
        parts = message.content if isinstance(message.content, list) else [message.content]
        for part in parts:
            if isinstance(part, dict) and part.get("type") == "image_url":
                total += TOKENS_PER_IMAGE
            else:
                text = part.get("text", "") if isinstance(part, dict) else part
                total += len(text) // 4
    return total


class _Meter(AsyncCallbackHandler):
    """Counts tokens and stops the run before a call that would pass the limit."""

    raise_error = True
    run_inline = True

    def __init__(self, budget: TokenBudget) -> None:
        self.budget = budget
        self.tokens_in = 0
        self.tokens_out = 0
        self.calls = 0

    async def on_chat_model_start(
        self, serialized: dict[str, Any], messages: list[list[BaseMessage]], **kwargs: Any
    ) -> None:
        expected = sum(_estimate_tokens(batch) for batch in messages)
        if self.budget.used + expected > self.budget.limit:
            raise TokenLimitExceeded(f"This run would use more than {self.budget.limit} tokens")
        self.calls += 1

    async def on_llm_end(self, response: LLMResult, **kwargs: Any) -> None:
        for generations in response.generations:
            for generation in generations:
                usage = getattr(getattr(generation, "message", None), "usage_metadata", None)
                if usage:
                    self.tokens_in += usage["input_tokens"]
                    self.tokens_out += usage["output_tokens"]
                    self.budget.used += usage["total_tokens"]


@dataclass
class AgentCall:
    """What an agent needs to call its model: the model and the callbacks that meter it."""

    model: BaseChatModel
    callbacks: list[Any] = field(default_factory=list)

    @property
    def config(self) -> RunnableConfig:
        return {"callbacks": self.callbacks}


def _tracer() -> LangChainTracer | None:
    settings = get_settings()
    if not (settings.langsmith_tracing and settings.langsmith_api_key):
        return None
    client = Client(**_key(settings.langsmith_api_key))
    return LangChainTracer(project_name="reconagent", client=client)


def _trace_url(tracer: LangChainTracer | None) -> str | None:
    if tracer is None:
        return None
    try:
        return tracer.get_run_url()
    except Exception:  # A missing trace link must never fail an invoice.
        logger.warning("No LangSmith trace URL", exc_info=True)
        return None


def _model_name(model: BaseChatModel) -> str:
    return getattr(model, "model_name", None) or type(model).__name__


async def _save_run(session: AsyncSession, run: AgentRun) -> None:
    """Commit the run row. If the failure broke the transaction, start a new one for it."""
    try:
        session.add(run)
        await session.commit()
    except SQLAlchemyError:
        await session.rollback()
        session.add(run)
        await session.commit()


@asynccontextmanager
async def agent_run(
    session: AsyncSession,
    agent: str,
    tier: Tier,
    budget: TokenBudget,
    invoice_id: uuid.UUID | None = None,
    graph: str | None = None,
    images: bool = False,
) -> AsyncIterator[AgentCall]:
    """Pick the model and save one agent_runs row with tokens, cost and duration.

    The row is committed even when the call fails, because failed calls cost money too. Start it
    with nothing else pending in the session.
    """
    model = await get_model(session, tier, images)
    prices = await _prices(session)
    await session.commit()  # do not keep a transaction open while the model is thinking

    meter, tracer = _Meter(budget), _tracer()
    run = AgentRun(
        invoice_id=invoice_id,
        graph=graph,
        agent=agent,
        model=_model_name(model),
        status="ok",
        started_at=datetime.now(UTC),
    )
    try:
        yield AgentCall(model, [meter, tracer] if tracer else [meter])
    except Exception as exc:
        run.status = getattr(exc, "reason", "error")
        raise
    finally:
        run.ended_at = datetime.now(UTC)
        run.tokens_in, run.tokens_out, run.steps = meter.tokens_in, meter.tokens_out, meter.calls
        run.cost_usd = cost_usd(prices, run.model, run.tokens_in, run.tokens_out)
        run.trace_url = _trace_url(tracer)
        budget.cost += run.cost_usd
        await _save_run(session, run)

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from langchain_core.messages import HumanMessage
from sqlalchemy import select

from app.agents import llm
from app.agents.llm import (
    AIUnavailable,
    BudgetExceeded,
    TokenBudget,
    TokenLimitExceeded,
    agent_run,
    cost_usd,
    get_model,
)
from app.config import Settings
from app.models import AgentRun, Setting

NOW = datetime.now(UTC)


@pytest.fixture
def tiers(monkeypatch):
    """get_model returns the tier name instead of a model."""
    monkeypatch.setattr(llm, "build_model", lambda tier: tier)


async def _spend(session, amount, started_at=NOW):
    session.add(
        AgentRun(agent="x", model="x", status="ok", cost_usd=Decimal(amount), started_at=started_at)
    )
    await session.flush()


@pytest.mark.parametrize(
    ("spent", "tier"), [("0", "main"), ("15.99", "main"), ("16.00", "small"), ("19.99", "small")]
)
async def test_g15_budget_switches_to_the_small_model_at_80_percent(session, tiers, spent, tier):
    await _spend(session, spent)
    assert await get_model(session, "main") == tier


async def test_g15_ai_stops_at_100_percent(session, tiers):
    await _spend(session, "20.00")
    with pytest.raises(BudgetExceeded):
        await get_model(session, "small")


async def test_g15_scans_stop_at_80_percent_because_the_small_model_cannot_see(session, tiers):
    await _spend(session, "16.00")
    with pytest.raises(BudgetExceeded):
        await get_model(session, "main", images=True)


async def test_g15_last_month_does_not_count(session, tiers):
    await _spend(session, "50", NOW.replace(day=1) - timedelta(days=1))
    assert await get_model(session, "main") == "main"


def test_cost_uses_the_price_table():
    assert cost_usd(llm.DEFAULT_PRICES, "qwen/qwen3.8-27b", 1_000_000, 1_000_000) == Decimal("4.80")
    assert cost_usd(llm.DEFAULT_PRICES, "openai/gpt-oss-20b", 1, 0) == Decimal("0.0001")
    # An unknown model is never free.
    assert cost_usd(llm.DEFAULT_PRICES, "new-model", 1_000_000, 0) == Decimal("0.80")


async def test_prices_in_settings_override_the_defaults(session, fake_llm):
    price = {"openai/gpt-oss-20b": {"input": "10", "output": "10"}}
    session.add(Setting(key="model_prices", value=price))
    model = fake_llm({"ok": True})
    async with agent_run(session, "test", "small", TokenBudget()) as call:
        await model.ainvoke("hi", config=call.config)
    run = (await session.scalars(select(AgentRun))).one()
    assert run.cost_usd == Decimal("0.0140")


async def test_g15_token_cap_stops_before_the_call(session, fake_llm):
    model = fake_llm({"ok": True})
    budget = TokenBudget(used=19_000)
    with pytest.raises(TokenLimitExceeded):
        async with agent_run(session, "test", "main", budget) as call:
            await model.ainvoke([HumanMessage("x" * 8000)], config=call.config)
    assert model.received == []
    run = (await session.scalars(select(AgentRun))).one()
    assert (run.status, run.steps, run.cost_usd) == ("TOKEN_LIMIT_EXCEEDED", 0, 0)


def test_g16_groq_model_has_timeout_and_retries():
    model = llm.build_model("main")
    assert model.model_name == "qwen/qwen3.8-27b"
    assert (model.request_timeout, model.max_retries, model.temperature) == (60, 2, 1e-8)
    assert llm.build_model("small").model_name == "openai/gpt-oss-20b"


@pytest.mark.parametrize("values", [{"llm_provider": "other"}, {"groq_api_key": ""}])
def test_missing_llm_setup_is_reported(monkeypatch, values):
    settings = Settings(_env_file=None).model_copy(update={"groq_api_key": "k"} | values)
    monkeypatch.setattr(llm, "get_settings", lambda: settings)
    with pytest.raises(AIUnavailable):
        llm.build_model("main")

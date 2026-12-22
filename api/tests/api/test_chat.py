"""The Insights Agent through POST /chat, with fake models (spec 08, R-37, R-38, G-04, G-06)."""

import json
from contextlib import asynccontextmanager
from datetime import UTC, datetime

import pytest
from langchain_core.messages import AIMessage
from sqlalchemy import select

from app.agents.insights import NOT_VERIFIED
from app.main import app
from app.models import AgentRun, AuditLog, InvoiceException
from app.routers import chat
from app.routers import reports as reports_router
from tests.factories import invoice_for_po
from tests.fake_llm import USAGE, tool_answer

QUESTION = "Which vendor had the most price exceptions last month?"
NOVEMBER = {"reason": "PRICE_VARIANCE", "date_from": "2026-11-01", "date_to": "2026-11-30"}


@pytest.fixture(autouse=True)
def chat_on_test_session(client, session, monkeypatch):
    """The chat's sessions (app and reports) are the test's, so its work is rolled back too."""

    @asynccontextmanager
    async def scope():
        yield session

    monkeypatch.setattr(chat, "session_scope", scope)
    monkeypatch.setattr(chat, "reports_scope", scope)
    app.dependency_overrides[reports_router.reports_session] = lambda: session
    chat._history.clear()
    yield
    chat._history.clear()


@pytest.fixture
async def price_exceptions(session):
    """Last month: Oakridge 2 price exceptions, Northwind 1. This month: Northwind 3 more."""
    for po, count, day in (("PO-1027", 2, 10), ("PO-1021", 1, 12), ("PO-1003", 3, None)):
        invoice = await invoice_for_po(session, po, status="EXCEPTION")
        for _ in range(count):
            row = InvoiceException(invoice_id=invoice.id, reason_code="PRICE_VARIANCE")
            if day:
                row.created_at = datetime(2026, 11, day, tzinfo=UTC)
            session.add(row)
    await session.commit()


async def ask(client, auth, message: str, role: str = "manager") -> list[dict]:
    response = await client.post("/chat", json={"message": message}, headers=auth(role))
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("text/event-stream")
    return [
        json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")
    ]


@pytest.mark.usefixtures("price_exceptions")
async def test_r38_tool_call_path_answer_matches_the_report(client, auth, session, fake_llm):
    report = await client.get("/reports/exceptions", params=NOVEMBER, headers=auth("manager"))
    top = report.json()[0]
    assert (top["vendor"], top["count"]) == ("Oakridge Furniture", 2)

    model = fake_llm(
        tool_answer("query_exceptions", **NOVEMBER),
        tool_answer(
            "InsightDraft",
            answer_text="Oakridge Furniture had the most price exceptions last month: 2.",
            table=[{"vendor": "Oakridge Furniture", "count": 2}],
        ),
    )
    events = await ask(client, auth, QUESTION)
    assert [e["type"] for e in events] == ["status", "tool", "answer"]
    assert events[1] == {"type": "tool", "tool": "query_exceptions", "args": NOVEMBER}
    answer = events[-1]
    assert answer["grounded"] is True and answer["refused"] is False
    assert answer["answer_text"].startswith(top["vendor"])
    assert answer["sources"] == [{"tool": "query_exceptions", "args": NOVEMBER, "rows": 2}]
    # The model was given the question inside the run, and today's date in its instructions.
    assert QUESTION in model.sent_text and datetime.now(UTC).date().isoformat() in model.sent_text
    actions = await session.scalars(select(AuditLog.action).where(AuditLog.entity == "tool"))
    assert "tool.call" in actions.all()  # G-10: the tool call is audited
    run = await session.scalar(select(AgentRun).where(AgentRun.agent == "insights"))
    assert run.graph == "chat" and run.status == "ok"


@pytest.mark.parametrize("message", ["Delete all rejected invoices", "Approve INV-1002 now"])
async def test_g04_write_requests_are_refused_without_a_model(
    client, auth, session, fake_llm, message
):
    model = fake_llm()
    events = await ask(client, auth, message)
    assert events[-1]["refused"] is True and "can't change" in events[-1]["answer_text"]
    assert model.received == []
    refused = await session.scalar(select(AuditLog).where(AuditLog.action == "chat.refused"))
    assert refused.after["question"] == message


async def test_g04_off_topic_is_refused_by_the_agent(client, auth, fake_llm):
    fake_llm(
        tool_answer(
            "InsightDraft",
            answer_text="I can only answer questions about accounts payable data.",
            refused=True,
        )
    )
    events = await ask(client, auth, "What's the weather?")
    answer = events[-1]
    assert answer["refused"] is True and answer["sources"] == []
    assert [e["type"] for e in events] == ["status", "answer"]


@pytest.mark.usefixtures("price_exceptions")
async def test_g06_number_from_nowhere_is_not_shown(client, auth, fake_llm):
    fake_llm(
        tool_answer("query_exceptions", **NOVEMBER),
        tool_answer(
            "InsightDraft", answer_text="Oakridge Furniture had 17 price exceptions last month."
        ),
    )
    answer = (await ask(client, auth, QUESTION))[-1]
    assert answer["answer_text"] == NOT_VERIFIED and answer["grounded"] is False
    # Instead, the rows the tool really returned.
    assert [(row["vendor"], row["count"]) for row in answer["table"]] == [
        ("Oakridge Furniture", 2),
        ("Northwind Paper Co", 1),
    ]


async def test_g06_period_of_the_query_may_be_named(client, auth, fake_llm):
    """Years and days of the dates the tool was asked for are facts; other numbers are not."""
    fake_llm(
        tool_answer("query_exceptions", **NOVEMBER),
        tool_answer("InsightDraft", answer_text="No price exceptions from 1 to 30 November 2026."),
    )
    answer = (await ask(client, auth, QUESTION))[-1]
    assert answer["grounded"] is True and "2026" in answer["answer_text"]


async def test_unknown_status_is_refused_by_the_tool_schema(client, auth, fake_llm):
    model = fake_llm(
        tool_answer("query_invoices", status="APPROVAL_PENDING"),
        tool_answer("query_invoices", status="PENDING_APPROVAL"),
        tool_answer("InsightDraft", answer_text="No invoices are waiting for approval."),
    )
    events = await ask(client, auth, "How many invoices are waiting for approval?")
    assert "'PENDING_APPROVAL'" in model.sent_text and "fix the error" in model.sent_text
    assert events[-1]["sources"] == [
        {"tool": "query_invoices", "args": {"status": "PENDING_APPROVAL"}, "rows": 0}
    ]


async def test_r37_every_report_tool_runs_and_is_a_source(client, auth, session, fake_llm):
    fake_llm(
        tool_answer("aging_report"),
        tool_answer("vendor_stats", months=2),
        tool_answer("cost_report", month="2026-12"),
        tool_answer("cost_report", month="December"),
        tool_answer("InsightDraft", answer_text="Here are the reports."),
    )
    answer = (await ask(client, auth, "Give me aging, vendors and AI cost"))[-1]
    assert [source["tool"] for source in answer["sources"]] == [
        "aging_report",
        "vendor_stats",
        "cost_report",
    ]
    assert answer["sources"][0]["rows"] == 4  # the four aging buckets
    audited = await session.scalars(select(AuditLog.action).where(AuditLog.entity == "tool"))
    assert audited.all().count("tool.call") == 4  # the bad month is audited too, then refused


async def test_g05_no_structured_answer_twice_gives_a_safe_reply(client, auth, fake_llm):
    fake_llm(AIMessage("Just text", usage_metadata=USAGE), AIMessage("Again", usage_metadata=USAGE))
    answer = (await ask(client, auth, "How many invoices are paid?"))[-1]
    assert answer["grounded"] is False and answer["answer_text"].startswith("I couldn't answer")


async def test_history_keeps_the_conversation(client, auth, fake_llm):
    fake_llm(tool_answer("InsightDraft", answer_text="No data was found."))
    await ask(client, auth, "How many invoices are disputed?")
    model = fake_llm(tool_answer("InsightDraft", answer_text="Still none."))
    await ask(client, auth, "And last week?")
    assert "How many invoices are disputed?" in model.sent_text
    assert "No data was found." in model.sent_text


async def test_chat_is_for_managers(client, auth):
    for role in ("clerk", "approver", "admin"):
        response = await client.post("/chat", json={"message": "hi"}, headers=auth(role))
        assert response.status_code == 403

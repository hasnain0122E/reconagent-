"""Dashboard and report endpoints (spec 08, R-36) against data whose answers are known."""

from collections import Counter
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import func, select

from app.main import app
from app.models import AgentRun, AuditLog, Invoice, InvoiceException
from app.models.enums import InvoiceStatus
from app.routers import reports as reports_router
from scripts.seed_demo_invoices import create_demo_invoices
from tests.conftest import user_id
from tests.factories import invoice_for_po

TODAY = datetime.now(UTC).date()
NOW = datetime.now(UTC)


@pytest.fixture
def reports_on_test_session(client, session):
    """Reports read the test's own data; tests/db/test_reports_engine.py covers the real role."""
    app.dependency_overrides[reports_router.reports_session] = lambda: session


def audit_row(invoice_id, action: str, status: str | None = None, at: datetime | None = None):
    row = AuditLog(
        actor_type="system",
        entity="invoice",
        entity_id=str(invoice_id),
        action=action,
        after={"status": status} if status else None,
    )
    if at:
        row.created_at = at
    return row


@pytest.fixture
async def known(session):
    """8 approved demo invoices, plus three that went through the checks with known history."""
    await create_demo_invoices(session)
    touchless = await invoice_for_po(session, "PO-1002", status=InvoiceStatus.APPROVED_FOR_PAYMENT)
    edited = await invoice_for_po(session, "PO-1003", status=InvoiceStatus.PENDING_APPROVAL)
    edited.last_edited_by = user_id("clerk")
    failed = await invoice_for_po(session, "PO-1004", status=InvoiceStatus.EXCEPTION)
    failed.is_urgent = True
    failed.due_date = TODAY - timedelta(days=45)  # 31-60
    edited.due_date = TODAY - timedelta(days=100)  # 90+
    started = NOW - timedelta(hours=30)
    touchless.created_at = started
    for invoice in (touchless, edited, failed):
        session.add(audit_row(invoice.id, "invoice.extracted", "EXTRACTED"))
    session.add(audit_row(touchless.id, "invoice.checked", "MATCHED"))
    session.add(audit_row(edited.id, "invoice.checked", "MATCHED"))
    session.add(audit_row(failed.id, "invoice.checked", "EXCEPTION"))
    session.add(
        audit_row(
            touchless.id, "invoice.approved", "APPROVED_FOR_PAYMENT", started + timedelta(hours=10)
        )
    )
    for reason, days_ago in (
        ("PRICE_VARIANCE", 1),
        ("QTY_EXCEEDS_RECEIPT", 2),
        ("TOTAL_VARIANCE", 45),
    ):
        row = InvoiceException(invoice_id=failed.id, reason_code=reason)
        row.created_at = NOW - timedelta(days=days_ago)
        session.add(row)
    session.add(AgentRun(agent="extraction", model="m", status="ok", cost_usd=Decimal("0.0123")))
    old = AgentRun(agent="extraction", model="m", status="ok", cost_usd=Decimal("0.5"))
    old.started_at = NOW - timedelta(days=40)
    session.add(old)
    await session.commit()


@pytest.mark.usefixtures("reports_on_test_session", "known")
async def test_r36_dashboard_equals_direct_counts(client, auth, session):
    response = await client.get("/reports/dashboard", headers=auth("manager"))
    assert response.status_code == 200, response.text
    board = response.json()

    direct = await session.execute(select(Invoice.status, func.count()).group_by(Invoice.status))
    assert board["counts_by_status"] == {status: count for status, count in direct}
    assert board["counts_by_status"]["APPROVED_FOR_PAYMENT"] == 9

    assert board["exceptions_by_reason"] == {"PRICE_VARIANCE": 1, "QTY_EXCEEDS_RECEIPT": 1}

    invoices = (await session.scalars(select(Invoice))).all()
    expected: dict[str, list] = {
        name: [0, Decimal(0)] for name in ("0-30", "31-60", "61-90", "90+")
    }
    for invoice in invoices:
        if invoice.status in ("PAID", "REJECTED") or invoice.due_date is None:
            continue
        days = (TODAY - invoice.due_date).days
        name = "0-30" if days <= 30 else "31-60" if days <= 60 else "61-90" if days <= 90 else "90+"
        expected[name][0] += 1
        expected[name][1] += invoice.total
    assert {b["bucket"]: [b["count"], Decimal(b["amount"])] for b in board["aging"]} == expected
    assert expected["31-60"][0] == 1 and expected["90+"][0] == 1

    assert Decimal(board["avg_cycle_hours"]) == Decimal("10.0")
    assert (board["touchless_matched"], board["touchless_extracted"]) == (1, 3)
    assert Decimal(board["touchless_rate"]) == Decimal("0.333")
    assert Decimal(board["ai_cost_month"]) == Decimal("0.0123")

    months = Counter(invoice.created_at.strftime("%Y-%m") for invoice in invoices)
    assert {m["month"]: m["count"] for m in board["monthly_volume"]} == dict(months)
    assert [u["invoice_number"] for u in board["urgent"]] == ["INV-PO-1004"]


@pytest.mark.usefixtures("reports_on_test_session", "known")
async def test_report_tables_and_csv(client, auth):
    response = await client.get(
        "/reports/exceptions", params={"reason": "price_variance"}, headers=auth("manager")
    )
    assert [(r["reason_code"], r["count"]) for r in response.json()] == [("PRICE_VARIANCE", 1)]
    since = (TODAY - timedelta(days=10)).isoformat()
    recent = await client.get(
        "/reports/exceptions", params={"date_from": since}, headers=auth("manager")
    )
    assert sorted(r["reason_code"] for r in recent.json()) == [
        "PRICE_VARIANCE",
        "QTY_EXCEEDS_RECEIPT",
    ]

    aging = await client.get("/reports/aging", headers=auth("manager"))
    assert aging.json()[0]["bucket"] == "90+"  # most overdue first
    csv = await client.get("/reports/aging", params={"format": "csv"}, headers=auth("manager"))
    assert csv.headers["content-type"].startswith("text/csv")
    assert csv.text.splitlines()[0] == (
        "id,invoice_number,vendor,status,total,due_date,days_overdue,bucket"
    )
    vendors = await client.get("/reports/vendors", params={"months": 1}, headers=auth("manager"))
    assert sum(row["invoices"] for row in vendors.json()) == 11

    cost = await client.get("/reports/ai-cost", headers=auth("admin"))
    assert [(r["agent"], r["cost_usd"]) for r in cost.json()] == [("extraction", "0.0123")]
    runs = await client.get("/reports/agent-runs", headers=auth("admin"))
    assert len(runs.json()) == 2


@pytest.mark.usefixtures("reports_on_test_session")
async def test_report_roles(client, auth):
    for path in ("/reports/dashboard", "/reports/aging", "/reports/exceptions", "/reports/vendors"):
        for role in ("clerk", "approver", "admin"):
            assert (await client.get(path, headers=auth(role))).status_code == 403, (path, role)
        assert (await client.get(path, headers=auth("manager"))).status_code == 200
    for path in ("/reports/ai-cost", "/reports/agent-runs"):
        assert (await client.get(path, headers=auth("manager"))).status_code == 403
        assert (await client.get(path, headers=auth("admin"))).status_code == 200
    bad = await client.get("/reports/ai-cost", params={"month": "2026-13"}, headers=auth("admin"))
    assert bad.status_code == 422

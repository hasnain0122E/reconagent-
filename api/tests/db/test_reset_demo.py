"""Tests for scripts/reset_demo.py (spec 10 demo safety)."""

from decimal import Decimal

from sqlalchemy import func, select

from app.models import AgentRun, AuditLog, BankStatement, Invoice, Vendor
from scripts.reset_demo import reset_demo
from scripts.seed import seed_id
from tests.factories import invoice_for_po


async def test_reset_demo_clears_operational_data_keeps_audit_and_reseeds(session):
    inv = await invoice_for_po(session, "PO-1002", invoice_number="INV-TEMP-RESET")
    session.add(
        AgentRun(
            invoice_id=inv.id,
            agent="extraction",
            model="test-model",
            status="ok",
            cost_usd=Decimal("0.0123"),
        )
    )
    session.add(
        BankStatement(
            filename="temp.csv",
            uploaded_by=seed_id("user", "approver@demo.local"),
            row_count=0,
        )
    )
    await session.flush()
    audit_before = await session.scalar(select(func.count()).select_from(AuditLog)) or 0

    summary = await reset_demo(session)

    assert summary["invoices"] >= 1
    assert summary["bank_statements"] >= 1
    assert summary["demo_invoices_seeded"] == 8

    # Temporary invoice & bank statement are gone; 8 bank demo invoices + 20 vendors remain.
    remaining_temp = await session.scalar(
        select(Invoice).where(Invoice.invoice_number == "INV-TEMP-RESET")
    )
    assert remaining_temp is None
    assert await session.scalar(select(func.count()).select_from(BankStatement)) == 0
    assert await session.scalar(select(func.count()).select_from(Invoice)) == 8
    assert await session.scalar(select(func.count()).select_from(Vendor)) == 20

    # G-15: AgentRun spend records are preserved so demo resets never wipe monthly AI budget.
    assert await session.scalar(select(func.count()).select_from(AgentRun)) >= 1

    # G-19: audit_log was never wiped and received a demo.reset entry.
    audit_after = await session.scalar(select(func.count()).select_from(AuditLog)) or 0
    assert audit_after > audit_before
    reset_log = await session.scalar(
        select(AuditLog).where(AuditLog.action == "demo.reset").limit(1)
    )
    assert reset_log is not None

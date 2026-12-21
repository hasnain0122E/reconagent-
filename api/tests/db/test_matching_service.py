import pytest
from sqlalchemy import func, select

from app.models import AuditLog, MatchResultRow
from app.models.enums import ActorType, InvoiceStatus
from app.schemas.matching import ReasonCode as Code
from app.services.matching_service import Actor, InvalidTransition, run_checks, transition_status
from scripts.seed import seed_id
from tests.conftest import user_id
from tests.factories import TODAY, invoice_for_po

CLERK = Actor(ActorType.USER, user_id("clerk"))


async def _check(session, invoice):
    result = await run_checks(session, invoice.id, today=TODAY)
    return result.reason_codes, invoice.status


async def _audit(session, invoice):
    query = select(AuditLog).where(AuditLog.entity_id == str(invoice.id)).order_by(AuditLog.id)
    return list(await session.scalars(query))


async def test_r20_clean_invoice_is_matched_and_saved(session):
    invoice = await invoice_for_po(session)
    assert await _check(session, invoice) == ([], InvoiceStatus.MATCHED)
    assert invoice.vendor_id == seed_id("vendor", "V002")
    assert all(line.matched_po_line_id for line in invoice.lines)

    query = select(MatchResultRow).where(MatchResultRow.invoice_id == invoice.id)
    saved = (await session.scalars(query)).one()
    assert (saved.passed, saved.reason_codes) == (True, [])
    assert len(saved.details["line_results"]) == len(invoice.lines)

    [row] = await _audit(session, invoice)
    assert (row.actor_type, row.before, row.after) == (
        "system",
        {"status": "EXTRACTED"},
        {"status": "MATCHED", "reason_codes": []},
    )


async def test_r15_price_variance_becomes_exception(session):
    invoice = await invoice_for_po(session, price_factor="1.10")
    codes, status = await _check(session, invoice)
    assert status == InvoiceStatus.EXCEPTION
    assert Code.PRICE_VARIANCE in codes


async def test_r16_partial_delivery_from_seed_is_flagged(session):
    codes, _ = await _check(session, await invoice_for_po(session, "PO-1003"))
    assert codes == [Code.QTY_EXCEEDS_RECEIPT]


async def test_r16_two_deliveries_from_seed_match(session):
    invoice = await invoice_for_po(session, "PO-1005")
    assert await _check(session, invoice) == ([], InvoiceStatus.MATCHED)


async def test_r19_closed_po_from_seed(session):
    codes, _ = await _check(session, await invoice_for_po(session, "PO-1001"))
    assert Code.PO_EXHAUSTED in codes


async def test_r19_two_invoices_exhaust_one_po(session):
    first = await invoice_for_po(session, qty_factor="0.6")
    second = await invoice_for_po(session, qty_factor="0.4", invoice_number="INV-B")
    third = await invoice_for_po(session, qty_factor="0.2", invoice_number="INV-C")
    assert (await _check(session, first))[1] == InvoiceStatus.MATCHED
    assert (await _check(session, second))[1] == InvoiceStatus.MATCHED
    codes, status = await _check(session, third)
    assert status == InvoiceStatus.EXCEPTION
    assert codes == [Code.PO_EXHAUSTED, Code.QTY_EXCEEDS_RECEIPT]


async def test_r12_duplicate_is_saved_and_points_to_the_original(session):
    original = await invoice_for_po(session)
    await _check(session, original)
    copy = await invoice_for_po(session)
    codes, status = await _check(session, copy)
    assert Code.DUPLICATE in codes
    assert (status, copy.duplicate_of) == (InvoiceStatus.EXCEPTION, original.id)

    # The clerk corrects a misread number: no longer a duplicate of anything.
    copy.invoice_number = "INV-OTHER"
    await transition_status(session, copy, InvoiceStatus.EXTRACTED, CLERK)
    codes, _ = await _check(session, copy)
    assert Code.DUPLICATE not in codes
    assert copy.duplicate_of is None


async def test_r13_near_duplicate(session):
    await _check(session, await invoice_for_po(session, invoice_number="INV-0042"))
    codes, _ = await _check(session, await invoice_for_po(session, invoice_number="inv 42"))
    assert Code.NEAR_DUPLICATE in codes


async def test_r10_unknown_vendor(session):
    invoice = await invoice_for_po(session, vendor_name="Nobody Inc", vendor_tax_id=None)
    codes, status = await _check(session, invoice)
    assert Code.UNKNOWN_VENDOR in codes
    assert (status, invoice.vendor_id) == (InvoiceStatus.UNKNOWN_VENDOR, None)


@pytest.mark.parametrize("name", ["Redwood Janitorial", "Falcon Industrial Parts"])
async def test_r11_blocked_vendor_puts_invoice_on_hold(session, name):
    invoice = await invoice_for_po(
        session, vendor_name=name, vendor_tax_id=None, po_number=None, total=100
    )
    codes, status = await _check(session, invoice)
    assert Code.VENDOR_BLOCKED in codes
    assert status == InvoiceStatus.ON_HOLD


async def test_r06_low_confidence_blocks_matching(session):
    codes, status = await _check(session, await invoice_for_po(session, field_confidence={}))
    assert (codes, status) == ([Code.LOW_CONFIDENCE], InvoiceStatus.EXCEPTION)


async def test_r31_urgent_flag_is_saved(session):
    invoice = await invoice_for_po(session, due_date=TODAY)
    await _check(session, invoice)
    assert invoice.is_urgent


async def test_checks_only_run_on_extracted_invoices(session):
    invoice = await invoice_for_po(session, status=InvoiceStatus.PAID)
    with pytest.raises(InvalidTransition):
        await run_checks(session, invoice.id, today=TODAY)
    assert await session.scalar(select(func.count()).select_from(MatchResultRow)) == 0


async def test_transition_rejects_forbidden_change(session):
    invoice = await invoice_for_po(session)
    with pytest.raises(InvalidTransition, match="from EXTRACTED to PAID"):
        await transition_status(session, invoice, InvoiceStatus.PAID, CLERK)
    assert await _audit(session, invoice) == []


async def test_g12_repeating_a_transition_does_nothing(session):
    invoice = await invoice_for_po(session)
    assert await transition_status(session, invoice, InvoiceStatus.NEEDS_MANUAL, CLERK)
    assert not await transition_status(session, invoice, InvoiceStatus.NEEDS_MANUAL, CLERK)
    [row] = await _audit(session, invoice)
    assert row.actor_id == str(user_id("clerk"))

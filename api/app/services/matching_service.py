"""Connects the pure rules in app/domain to the database."""

import uuid
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from pydantic_core import to_jsonable_python
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.domain.arithmetic import recompute
from app.domain.confidence import implausible_dates, incomplete_lines, low_confidence_fields
from app.domain.duplicates import DuplicateResult, check_duplicates
from app.domain.matching import three_way_match
from app.domain.status import can_transition, status_after_checks
from app.domain.urgency import PaymentTerms, is_urgent
from app.domain.vendors import VendorMatch, match_vendor
from app.models import (
    GoodsReceipt,
    GRNLine,
    Invoice,
    InvoiceLine,
    MatchResultRow,
    POLine,
    PurchaseOrder,
    Vendor,
)
from app.models.enums import ActorType, InvoiceStatus
from app.schemas.invoice import InvoiceExtract, InvoiceLineExtract
from app.schemas.matching import (
    ExistingInvoice,
    GRNLineRecord,
    MatchResult,
    POLineRecord,
    PORecord,
    ReasonCode,
    VendorRecord,
)
from app.services import audit
from app.services.settings import get_rule_settings

# Invoices in these statuses have used up received quantity on their PO.
BILLED_STATUSES = (
    InvoiceStatus.MATCHED,
    InvoiceStatus.PENDING_APPROVAL,
    InvoiceStatus.APPROVED_FOR_PAYMENT,
    InvoiceStatus.PAID,
)


@dataclass(frozen=True)
class Actor:
    type: ActorType
    id: uuid.UUID | str | None = None


SYSTEM = Actor(ActorType.SYSTEM)


class InvalidTransition(Exception):
    def __init__(self, current: str, new: str) -> None:
        super().__init__(f"An invoice cannot go from {current} to {new}")


async def transition_status(
    session: AsyncSession,
    invoice: Invoice,
    new_status: InvoiceStatus,
    actor: Actor,
    action: str = "invoice.status",
    details: dict[str, Any] | None = None,
) -> bool:
    """The only place that changes invoices.status. Validates, then writes the audit row.

    Locks the row and reads the current status first. Repeating the same change does nothing and
    returns False (G-12), so a retried step cannot write a second audit row.
    """
    await session.flush()
    await session.refresh(invoice, ["status"], with_for_update=True)
    if invoice.status == new_status:
        return False
    if not can_transition(invoice.status, new_status):
        raise InvalidTransition(invoice.status, new_status)
    before = invoice.status
    invoice.status = new_status
    await audit.log(
        session,
        actor.type,
        actor.id,
        "invoice",
        invoice.id,
        action,
        before={"status": before},
        after={"status": new_status, **(details or {})},
    )
    return True


@dataclass(frozen=True)
class Evaluation:
    """Outcome of every check for one invoice. Nothing has been saved yet."""

    status: InvoiceStatus
    result: MatchResult
    vendor: VendorMatch
    duplicate: DuplicateResult


async def _load_existing(session: AsyncSession, vendor_id: uuid.UUID) -> list[ExistingInvoice]:
    query = select(
        Invoice.id, Invoice.vendor_id, Invoice.invoice_number, Invoice.invoice_date, Invoice.total
    ).where(Invoice.vendor_id == vendor_id, Invoice.duplicate_of.is_(None))
    rows = (await session.execute(query)).mappings()
    return [ExistingInvoice.model_validate(dict(row)) for row in rows]


async def _billed_quantities(
    session: AsyncSession, po_id: uuid.UUID, invoice_id: uuid.UUID
) -> dict[uuid.UUID, Decimal]:
    """Quantity per PO line on other invoices that already passed the checks."""
    query = (
        select(InvoiceLine.matched_po_line_id, func.sum(InvoiceLine.qty))
        .join(Invoice, Invoice.id == InvoiceLine.invoice_id)
        .join(POLine, POLine.id == InvoiceLine.matched_po_line_id)
        .where(
            POLine.po_id == po_id,
            Invoice.id != invoice_id,
            Invoice.status.in_(BILLED_STATUSES),
        )
        .group_by(InvoiceLine.matched_po_line_id)
    )
    return {line_id: qty or Decimal(0) for line_id, qty in await session.execute(query)}


async def _load_po(
    session: AsyncSession, po_number: str, invoice_id: uuid.UUID
) -> tuple[PORecord | None, list[GRNLineRecord]]:
    query = (
        select(PurchaseOrder)
        .where(func.upper(PurchaseOrder.po_number) == po_number.strip().upper())
        .options(selectinload(PurchaseOrder.lines))
        # Two invoices for one PO are checked one after the other, never at the same time.
        .with_for_update()
    )
    po = (await session.execute(query)).scalar_one_or_none()
    if po is None:
        return None, []
    billed = await _billed_quantities(session, po.id, invoice_id)
    received = await session.scalars(
        select(GRNLine).join(GoodsReceipt).where(GoodsReceipt.po_id == po.id)
    )
    record = PORecord(
        po_number=po.po_number,
        vendor_id=po.vendor_id,
        status=po.status,
        currency=po.currency,
        lines=[
            POLineRecord(
                id=line.id,
                line_no=line.line_no,
                sku=line.sku,
                description=line.description,
                unit_price=line.unit_price,
                qty_ordered=line.qty_ordered,
                qty_invoiced=line.qty_invoiced + billed.get(line.id, Decimal(0)),
            )
            for line in po.lines
        ],
    )
    return record, [
        GRNLineRecord(po_line_id=line.po_line_id, qty_received=line.qty_received)
        for line in received
    ]


async def evaluate(
    session: AsyncSession,
    extract: InvoiceExtract,
    invoice_id: uuid.UUID | None = None,
    today: date | None = None,
) -> Evaluation:
    """Run every check. All failures are collected, so a person sees them together."""
    settings = await get_rule_settings(session)
    invoice_id = invoice_id or uuid.uuid4()
    codes: list[ReasonCode] = []
    details: dict[str, Any] = {}

    vendors = await session.scalars(select(Vendor))
    vendor = match_vendor(
        extract,
        [VendorRecord.model_validate(v, from_attributes=True) for v in vendors],
    )
    duplicate = DuplicateResult()
    if vendor.vendor_id is None:
        codes.append(ReasonCode.UNKNOWN_VENDOR)
    else:
        details["vendor"] = {"method": vendor.method, "score": round(vendor.score, 1)}
        if vendor.blocked:
            codes.append(ReasonCode.VENDOR_BLOCKED)
        # Two copies of one invoice arriving together must not both pass as "the first".
        await session.execute(
            select(Vendor.id).where(Vendor.id == vendor.vendor_id).with_for_update()
        )
        candidate = ExistingInvoice(
            id=invoice_id,
            vendor_id=vendor.vendor_id,
            invoice_number=extract.invoice_number,
            invoice_date=extract.invoice_date,
            total=extract.total,
        )
        duplicate = check_duplicates(
            candidate, await _load_existing(session, vendor.vendor_id), settings.near_dup_days
        )
        if duplicate.reason:
            codes.append(duplicate.reason)
            details["duplicate_of"] = duplicate.invoice_id

    arithmetic = recompute(extract)
    if not arithmetic.ok:
        codes.append(ReasonCode.ARITHMETIC_MISMATCH)
        details["arithmetic"] = arithmetic.mismatches

    unsure = (
        low_confidence_fields(extract)
        + incomplete_lines(extract)
        + implausible_dates(extract, today or date.today())
    )
    if unsure:
        codes.append(ReasonCode.LOW_CONFIDENCE)
        details["confirm_fields"] = list(dict.fromkeys(unsure))

    po, grn_lines = None, []
    if extract.po_number:
        po, grn_lines = await _load_po(session, extract.po_number, invoice_id)
    match = three_way_match(extract, po, grn_lines, settings, vendor.vendor_id)

    codes += match.reason_codes
    result = match.model_copy(
        update={
            "passed": not codes,
            "reason_codes": codes,
            "details": to_jsonable_python(details | match.details),
        }
    )
    return Evaluation(status_after_checks(codes), result, vendor, duplicate)


def extract_from_invoice(invoice: Invoice) -> InvoiceExtract:
    return InvoiceExtract(
        **{
            name: getattr(invoice, name)
            for name in InvoiceExtract.model_fields
            if name not in ("lines", "field_confidence")
        },
        field_confidence=invoice.field_confidence or {},
        lines=[
            InvoiceLineExtract(
                description=line.description,
                qty=line.qty,
                unit_price=line.unit_price,
                line_total=line.line_total,
            )
            for line in invoice.lines
        ],
    )


async def run_checks(
    session: AsyncSession,
    invoice_id: uuid.UUID,
    actor: Actor = SYSTEM,
    today: date | None = None,
) -> MatchResult:
    """Check an EXTRACTED invoice, save the result and set its next status."""
    today = today or date.today()
    invoice = await session.get_one(
        Invoice, invoice_id, options=[selectinload(Invoice.lines)], populate_existing=True
    )
    if invoice.status != InvoiceStatus.EXTRACTED:
        raise InvalidTransition(invoice.status, InvoiceStatus.MATCHED)
    evaluation = await evaluate(session, extract_from_invoice(invoice), invoice.id, today)
    result, vendor_id = evaluation.result, evaluation.vendor.vendor_id
    vendor = await session.get(Vendor, vendor_id) if vendor_id else None

    # Set together: the unique index (R-12) skips rows that have duplicate_of.
    is_duplicate = evaluation.duplicate.reason == ReasonCode.DUPLICATE
    invoice.duplicate_of = evaluation.duplicate.invoice_id if is_duplicate else None
    invoice.vendor_id = vendor_id
    terms = PaymentTerms(vendor.payment_terms_days, vendor.early_discount_days) if vendor else None
    invoice.is_urgent = is_urgent(
        invoice.invoice_date, invoice.due_date, terms or PaymentTerms(), today
    )
    matched = {line.line_no: line.po_line_id for line in result.line_results}
    for number, line in enumerate(invoice.lines, start=1):
        line.matched_po_line_id = matched.get(number)

    session.add(
        MatchResultRow(
            invoice_id=invoice.id,
            passed=result.passed,
            reason_codes=list(result.reason_codes),
            details=result.model_dump(mode="json", exclude={"passed", "reason_codes"}),
        )
    )
    await transition_status(
        session,
        invoice,
        evaluation.status,
        actor,
        action="invoice.checked",
        details={"reason_codes": list(result.reason_codes)},
    )
    return result

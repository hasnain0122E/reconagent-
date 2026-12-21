# Adapted from mshojaei77/invoice-to-pay-agent (MIT)
"""R-14 to R-20: three-way match of invoice, purchase order and goods received."""

import re
import uuid
from collections import defaultdict
from collections.abc import Sequence
from decimal import Decimal

from rapidfuzz import fuzz, utils

from app.domain.arithmetic import to_cents
from app.schemas.invoice import InvoiceExtract
from app.schemas.matching import (
    GRNLineRecord,
    LineMatch,
    MatchResult,
    POLineRecord,
    PORecord,
    ReasonCode,
)
from app.schemas.settings import RuleSettings

MIN_DESCRIPTION_SCORE = 85


def _within(actual: Decimal, expected: Decimal, pct: Decimal, limit: Decimal) -> bool:
    """True if the difference is at most the smaller of a percentage and a fixed amount."""
    return abs(actual - expected) <= min(abs(expected) * pct, limit)


def price_within_tolerance(price: Decimal, po_price: Decimal, settings: RuleSettings) -> bool:
    """R-15"""
    return _within(price, po_price, settings.price_tolerance_pct, settings.price_tolerance_abs)


def total_within_tolerance(total: Decimal, expected: Decimal, settings: RuleSettings) -> bool:
    """R-17"""
    return _within(total, expected, settings.total_tolerance_pct, settings.total_tolerance_abs)


def _find_po_line(
    description: str | None, po_lines: Sequence[POLineRecord]
) -> tuple[POLineRecord | None, float]:
    """By SKU if the description contains one, else the most similar description."""
    if not description:
        return None, 0
    for line in po_lines:
        if line.sku and re.search(
            rf"(?<![\w-]){re.escape(line.sku)}(?![\w-])", description, flags=re.IGNORECASE
        ):
            return line, 100
    scored = [
        (
            fuzz.token_sort_ratio(description, line.description, processor=utils.default_process),
            line,
        )
        for line in po_lines
    ]
    score, best = max(scored, key=lambda pair: pair[0], default=(0, None))
    return (best, score) if score >= MIN_DESCRIPTION_SCORE else (None, score)


def _is_exhausted(po: PORecord) -> bool:
    """R-19"""
    return po.status != "open" or all(line.qty_invoiced >= line.qty_ordered for line in po.lines)


def _result(
    codes: list[ReasonCode], lines: list[LineMatch] | None = None, **values: object
) -> MatchResult:
    unique = list(dict.fromkeys(codes))
    return MatchResult(passed=not unique, reason_codes=unique, line_results=lines or [], **values)


def three_way_match(
    invoice: InvoiceExtract,
    po: PORecord | None,
    grn_lines: Sequence[GRNLineRecord],
    settings: RuleSettings,
    vendor_id: uuid.UUID | None = None,
) -> MatchResult:
    """Compare the invoice with its PO and receipts and list every failed rule (R-20)."""
    total = invoice.total or Decimal(0)
    if total < 0:
        # A credit note gives money back. It must never be matched as something to pay.
        return _result([ReasonCode.TOTAL_VARIANCE], details={"note": "credit note"})
    if not invoice.po_number:
        # R-14: small invoices are allowed without a PO.
        needs_po = total > settings.po_required_over
        return _result([ReasonCode.MISSING_PO] if needs_po else [], details={"po_checked": False})
    if po is None or (vendor_id is not None and po.vendor_id != vendor_id):
        # A PO that belongs to another vendor is not a PO for this invoice.
        return _result([ReasonCode.PO_NOT_FOUND], details={"po_number": invoice.po_number})

    codes: list[ReasonCode] = []
    if _is_exhausted(po):
        codes.append(ReasonCode.PO_EXHAUSTED)

    received: dict[uuid.UUID, Decimal] = defaultdict(Decimal)
    for grn_line in grn_lines:
        received[grn_line.po_line_id] += grn_line.qty_received
    # Grows line by line, so splitting one PO line over two invoice lines cannot hide anything.
    billed = {line.id: line.qty_invoiced for line in po.lines}

    line_results: list[LineMatch] = []
    expected = invoice.tax or Decimal(0)
    for number, line in enumerate(invoice.lines, start=1):
        po_line, score = _find_po_line(line.description, po.lines)
        result = LineMatch(
            line_no=number,
            description=line.description,
            qty=line.qty,
            unit_price=line.unit_price,
            match_score=round(score, 1),
        )
        line_results.append(result)
        if po_line is None:
            result.reason_codes.append(ReasonCode.UNORDERED_ITEM)
            continue

        result.po_line_id = po_line.id
        result.po_line_no = po_line.line_no
        result.po_unit_price = po_line.unit_price
        result.qty_received = received[po_line.id]
        result.qty_already_invoiced = billed[po_line.id]
        if line.unit_price is None or not price_within_tolerance(
            line.unit_price, po_line.unit_price, settings
        ):
            result.reason_codes.append(ReasonCode.PRICE_VARIANCE)
        # R-16. A missing or negative quantity cannot be confirmed as received either.
        qty = line.qty
        if qty is None or qty < 0 or billed[po_line.id] + qty > received[po_line.id]:
            result.reason_codes.append(ReasonCode.QTY_EXCEEDS_RECEIPT)
        billed[po_line.id] += max(qty or Decimal(0), Decimal(0))
        expected += (qty or Decimal(0)) * po_line.unit_price

    codes += [code for result in line_results for code in result.reason_codes]
    expected = to_cents(expected)
    details: dict[str, object] = {"po_checked": True, "po_number": po.po_number}
    same_currency = not invoice.currency or invoice.currency.upper() == po.currency.upper()
    if not same_currency:
        # Amounts in different currencies cannot be compared, and we do not convert.
        details["currency"] = {"invoice": invoice.currency, "po": po.currency}
    if not same_currency or not total_within_tolerance(total, expected, settings):
        codes.append(ReasonCode.TOTAL_VARIANCE)
    return _result(codes, line_results, expected_total=expected, details=details)

"""R-21, R-24: the numbers behind an exception, worked out by code so the AI only has to cite them.

No model may do arithmetic (CLAUDE.md hard rule 2). Every difference and percentage an
explanation or email may mention is computed here, and the grounding check (G-06) only lets
through numbers that appear in these facts or in tool results.
"""

from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from app.schemas.matching import MatchResult, ReasonCode
from app.schemas.settings import RuleSettings

CENT = Decimal("0.01")


def _money(value: Decimal) -> str:
    return str(value.quantize(CENT, rounding=ROUND_HALF_UP))


def _percent(part: Decimal, whole: Decimal) -> str:
    return _money(part / whole * 100) if whole else "0.00"


def exception_facts(
    result: MatchResult,
    invoice_total: Decimal | None,
    invoice_number: str | None,
    po_number: str | None,
    settings: RuleSettings,
) -> list[dict[str, Any]]:
    """One plain fact per failed check, with every number already computed. Money as text."""
    facts: list[dict[str, Any]] = []
    for line in result.line_results:
        for code in line.reason_codes:
            fact: dict[str, Any] = {"reason_code": code, "line_no": line.line_no}
            fact["description"] = line.description
            if code == ReasonCode.PRICE_VARIANCE and line.unit_price and line.po_unit_price:
                difference = line.unit_price - line.po_unit_price
                allowed = min(
                    line.po_unit_price * settings.price_tolerance_pct, settings.price_tolerance_abs
                )
                fact |= {
                    "invoice_unit_price": _money(line.unit_price),
                    "po_unit_price": _money(line.po_unit_price),
                    "difference_per_unit": _money(abs(difference)),
                    "difference_percent": _percent(abs(difference), line.po_unit_price),
                    "direction": "higher" if difference > 0 else "lower",
                    "allowed_difference_per_unit": _money(allowed),
                }
                if line.qty is not None:
                    fact["difference_for_line"] = _money(abs(difference) * line.qty)
            elif code == ReasonCode.QTY_EXCEEDS_RECEIPT and line.qty is not None:
                received = line.qty_received or Decimal(0)
                billed = line.qty_already_invoiced or Decimal(0)
                fact |= {
                    "invoiced_qty": str(line.qty),
                    "received_qty": str(received),
                    "already_invoiced_qty": str(billed),
                    "qty_over_receipt": str(line.qty + billed - received),
                }
            facts.append(fact)

    line_codes = {code for line in result.line_results for code in line.reason_codes}
    for code in result.reason_codes:
        if code in line_codes:
            continue
        fact = {"reason_code": code}
        if (
            code == ReasonCode.TOTAL_VARIANCE
            and invoice_total is not None
            and result.expected_total
        ):
            difference = invoice_total - result.expected_total
            fact |= {
                "invoice_total": _money(invoice_total),
                "expected_total": _money(result.expected_total),
                "difference": _money(abs(difference)),
                "difference_percent": _percent(abs(difference), result.expected_total),
                "direction": "higher" if difference > 0 else "lower",
            }
        facts.append(fact)
    header = {"invoice_number": invoice_number, "po_number": po_number}
    if invoice_total is not None:
        header["invoice_total"] = _money(invoice_total)
    return [header, *facts]

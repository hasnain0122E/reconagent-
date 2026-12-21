"""R-08: code recomputes every total. The AI's own sums are never trusted."""

from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal

from app.schemas.invoice import InvoiceExtract

CENT = Decimal("0.01")


def to_cents(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class Mismatch:
    field: str
    stated: Decimal
    computed: Decimal


@dataclass(frozen=True)
class ArithmeticResult:
    subtotal: Decimal
    total: Decimal
    mismatches: list[Mismatch] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.mismatches


def recompute(extract: InvoiceExtract) -> ArithmeticResult:
    """Compare stated totals with recomputed ones; more than $0.01 apart is a mismatch.

    Missing values are not compared. A missing required value is flagged by confidence.py.
    """
    mismatches: list[Mismatch] = []

    def check(name: str, stated: Decimal | None, computed: Decimal) -> Decimal:
        """Record a mismatch and return the stated value, or the computed one if missing."""
        if stated is None:
            return computed
        if abs(stated - computed) > CENT:
            mismatches.append(Mismatch(name, stated, computed))
        return stated

    line_totals: list[Decimal] = []
    for number, line in enumerate(extract.lines, start=1):
        if line.qty is None or line.unit_price is None:
            line_totals.append(line.line_total or Decimal(0))
            continue
        computed = to_cents(line.qty * line.unit_price)
        line_totals.append(check(f"lines[{number}].line_total", line.line_total, computed))

    subtotal = to_cents(sum(line_totals, Decimal(0)))
    total = to_cents(check("subtotal", extract.subtotal, subtotal) + (extract.tax or Decimal(0)))
    check("total", extract.total, total)
    return ArithmeticResult(subtotal=subtotal, total=total, mismatches=mismatches)

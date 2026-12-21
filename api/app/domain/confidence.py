"""R-06 and G-08: which fields a person must confirm before the invoice can match."""

from datetime import date
from decimal import Decimal

from app.schemas.invoice import InvoiceExtract

REQUIRED_FIELDS = ("vendor_name", "invoice_number", "invoice_date", "total", "lines")
THRESHOLD = Decimal("0.80")


def low_confidence_fields(
    extract: InvoiceExtract, threshold: float | Decimal = THRESHOLD
) -> list[str]:
    """Required fields that are missing, below the threshold, or have no reported confidence."""
    return [
        name
        for name in REQUIRED_FIELDS
        if getattr(extract, name) in (None, "", [])
        or Decimal(str(extract.field_confidence.get(name, 0))) < Decimal(str(threshold))
    ]


def incomplete_lines(extract: InvoiceExtract) -> list[str]:
    """Line values that are missing, so the line cannot be checked against the PO."""
    return [
        f"lines[{number}].{name}"
        for number, line in enumerate(extract.lines, start=1)
        for name in ("qty", "unit_price")
        if getattr(line, name) is None
    ]


def implausible_dates(extract: InvoiceExtract, today: date) -> list[str]:
    """Dates that are readable but cannot be right, so they are probably misread."""
    fields = []
    if extract.invoice_date and extract.invoice_date > today:
        fields.append("invoice_date")
    if extract.invoice_date and extract.due_date and extract.due_date < extract.invoice_date:
        fields.append("due_date")
    return fields

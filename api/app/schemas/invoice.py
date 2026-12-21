# Adapted from mshojaei77/invoice-to-pay-agent (MIT)
"""What the Extraction Agent reads from a document.

Nothing is rejected here for being wrong (bad totals, future dates, credit notes): the checks in
app/domain flag those for a person. A value that is not visible is null, never guessed (R-07).
"""

from datetime import date
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class InvoiceLineExtract(BaseModel):
    model_config = ConfigDict(extra="forbid")

    description: str | None = None
    qty: Decimal | None = None
    unit_price: Decimal | None = None
    line_total: Decimal | None = None


class InvoiceExtract(BaseModel):
    model_config = ConfigDict(extra="forbid")

    vendor_name: str | None = None
    vendor_tax_id: str | None = None
    invoice_number: str | None = None
    invoice_date: date | None = None
    due_date: date | None = None
    po_number: str | None = None
    currency: str | None = None
    lines: list[InvoiceLineExtract]
    subtotal: Decimal | None = None
    tax: Decimal | None = None
    total: Decimal | None = None
    field_confidence: dict[str, float] = Field(default_factory=dict)

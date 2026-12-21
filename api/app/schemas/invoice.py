# Adapted from mshojaei77/invoice-to-pay-agent (MIT)
"""What the Extraction Agent reads from a document.

Nothing is rejected here for being wrong (bad totals, future dates, credit notes): the checks in
app/domain flag those for a person. A value that is not visible is null, never guessed (R-07).
"""

from datetime import date
from decimal import Decimal
from typing import Annotated, Any

from pydantic import AfterValidator, BaseModel, BeforeValidator, ConfigDict, Field

CURRENCY_SYMBOLS = {"$": "USD", "US$": "USD", "€": "EUR", "£": "GBP"}
MAX_AMOUNT = Decimal("999999999999.99")  # what NUMERIC(14,2) can hold


def _clean_text(value: object) -> object:
    """Trim, drop NUL characters (Postgres rejects them), and treat empty text as missing."""
    if isinstance(value, str):
        return value.replace("\x00", "").strip() or None
    return value


def _currency_code(value: str | None) -> str | None:
    return CURRENCY_SYMBOLS.get(value, value.upper()) if value else None


def _storable(value: Decimal | None) -> Decimal | None:
    if value is not None and abs(value) > MAX_AMOUNT:
        raise ValueError("number is too large")
    return value


def _valid_scores(scores: dict[str, float]) -> dict[str, float]:
    if any(not 0 <= score <= 1 for score in scores.values()):
        raise ValueError("confidence must be between 0 and 1")
    return scores


Text = Annotated[str | None, BeforeValidator(_clean_text)]
Number = Annotated[Decimal | None, AfterValidator(_storable)]


def _all_required(schema: dict[str, Any]) -> None:
    """Models leave out optional fields even when they are printed. They may still send null."""
    schema["required"] = list(schema["properties"])


STRICT = ConfigDict(extra="forbid", json_schema_extra=_all_required)


class InvoiceLineExtract(BaseModel):
    model_config = STRICT

    description: Text = None
    qty: Number = None
    unit_price: Number = None
    line_total: Number = None


class InvoiceExtract(BaseModel):
    """The data printed on one invoice."""

    model_config = STRICT

    vendor_name: Text = None
    vendor_tax_id: Text = None
    invoice_number: Text = None
    invoice_date: date | None = None
    due_date: date | None = None
    po_number: Text = None
    currency: Annotated[Text, AfterValidator(_currency_code)] = None
    lines: list[InvoiceLineExtract]
    subtotal: Number = None
    tax: Number = None
    total: Number = None
    field_confidence: Annotated[dict[str, float], AfterValidator(_valid_scores)] = Field(
        default_factory=dict
    )


class Transcript(BaseModel):
    """The text of scanned pages."""

    model_config = ConfigDict(extra="forbid")

    text: Annotated[str, BeforeValidator(_clean_text)]
    confidence: float = Field(ge=0, le=1)

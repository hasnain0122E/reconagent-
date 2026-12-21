"""Inputs and results of the deterministic checks. Plain data, no database objects."""

import uuid
from datetime import date
from decimal import Decimal
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class ReasonCode(StrEnum):
    ARITHMETIC_MISMATCH = "ARITHMETIC_MISMATCH"  # R-08
    UNKNOWN_VENDOR = "UNKNOWN_VENDOR"  # R-10
    VENDOR_BLOCKED = "VENDOR_BLOCKED"  # R-11
    DUPLICATE = "DUPLICATE"  # R-12
    NEAR_DUPLICATE = "NEAR_DUPLICATE"  # R-13
    MISSING_PO = "MISSING_PO"  # R-14
    PO_NOT_FOUND = "PO_NOT_FOUND"
    PRICE_VARIANCE = "PRICE_VARIANCE"  # R-15
    QTY_EXCEEDS_RECEIPT = "QTY_EXCEEDS_RECEIPT"  # R-16
    TOTAL_VARIANCE = "TOTAL_VARIANCE"  # R-17
    UNORDERED_ITEM = "UNORDERED_ITEM"  # R-18
    PO_EXHAUSTED = "PO_EXHAUSTED"  # R-19
    LOW_CONFIDENCE = "LOW_CONFIDENCE"  # R-06, G-08


class VendorRecord(BaseModel):
    id: uuid.UUID
    name: str
    tax_id: str | None = None
    status: str = "active"


class ExistingInvoice(BaseModel):
    id: uuid.UUID
    vendor_id: uuid.UUID
    invoice_number: str | None
    invoice_date: date | None
    total: Decimal | None


class POLineRecord(BaseModel):
    id: uuid.UUID
    line_no: int
    sku: str | None = None
    description: str
    unit_price: Decimal
    qty_ordered: Decimal
    # Quantity already billed: earlier invoices plus what the purchasing system reported.
    qty_invoiced: Decimal = Decimal(0)


class PORecord(BaseModel):
    po_number: str
    vendor_id: uuid.UUID
    status: str = "open"
    currency: str = "USD"
    lines: list[POLineRecord]


class GRNLineRecord(BaseModel):
    po_line_id: uuid.UUID
    qty_received: Decimal


class LineMatch(BaseModel):
    """One invoice line next to its PO line, so the UI can show them side by side."""

    line_no: int
    description: str | None
    qty: Decimal | None
    unit_price: Decimal | None
    po_line_id: uuid.UUID | None = None
    po_line_no: int | None = None
    po_unit_price: Decimal | None = None
    qty_received: Decimal | None = None
    qty_already_invoiced: Decimal | None = None
    match_score: float | None = None
    reason_codes: list[ReasonCode] = Field(default_factory=list)


class MatchResult(BaseModel):
    passed: bool
    reason_codes: list[ReasonCode]
    line_results: list[LineMatch] = Field(default_factory=list)
    expected_total: Decimal | None = None
    details: dict[str, Any] = Field(default_factory=dict)

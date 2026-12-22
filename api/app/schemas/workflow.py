"""Request and response bodies of the invoice workflow routes."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.invoice import Number, Text

EDITABLE_FIELDS = (
    "vendor_name",
    "vendor_tax_id",
    "invoice_number",
    "invoice_date",
    "due_date",
    "po_number",
    "currency",
    "subtotal",
    "tax",
    "total",
)


class Row(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class InvoiceSummary(Row):
    id: uuid.UUID
    invoice_number: str | None
    vendor_id: uuid.UUID | None
    vendor_name: str | None
    total: Decimal | None
    currency: str | None
    status: str
    is_urgent: bool
    invoice_date: date | None
    due_date: date | None
    created_at: datetime


def summary(invoice: Any, vendor_name: str | None) -> InvoiceSummary:
    """The list view of an invoice, with the vendor's name from the vendor table when known."""
    data = InvoiceSummary.model_validate(invoice).model_dump()
    return InvoiceSummary(**data | {"vendor_name": vendor_name or invoice.vendor_name})


class InvoicePage(BaseModel):
    items: list[InvoiceSummary]
    total: int
    page: int
    page_size: int


class LineOut(Row):
    line_no: int
    description: str | None
    qty: Decimal | None
    unit_price: Decimal | None
    line_total: Decimal | None
    matched_po_line_id: uuid.UUID | None


class MatchOut(Row):
    passed: bool
    reason_codes: list[str]
    details: dict[str, Any]
    created_at: datetime


class ExceptionOut(Row):
    id: uuid.UUID
    invoice_id: uuid.UUID
    reason_code: str
    ai_summary: str | None
    suggested_action: str | None
    cited_numbers: list[Any] | None
    resolution: str | None
    resolved_at: datetime | None
    created_at: datetime


class EmailOut(Row):
    id: uuid.UUID
    invoice_id: uuid.UUID
    to_email: str
    subject: str
    body: str
    status: str
    approved_by: uuid.UUID | None
    sent_at: datetime | None
    created_at: datetime


class ApprovalOut(Row):
    approver_id: uuid.UUID
    level: int
    decision: str
    comment: str | None
    created_at: datetime


class AuditOut(Row):
    actor_type: str
    actor_id: str | None
    action: str
    before: dict[str, Any] | None
    after: dict[str, Any] | None
    created_at: datetime


class ActionOption(BaseModel):
    """One thing the current user could do now. `reason` says why not, for a disabled button."""

    action: str
    allowed: bool
    reason: str | None = None


class InvoiceDetail(InvoiceSummary):
    vendor_tax_id: str | None
    po_number: str | None
    subtotal: Decimal | None
    tax: Decimal | None
    uploaded_by: uuid.UUID | None
    last_edited_by: uuid.UUID | None
    accepted_by: uuid.UUID | None
    accept_reason: str | None
    field_confidence: dict[str, Any] | None
    duplicate_of: uuid.UUID | None
    lines: list[LineOut]
    match_result: MatchOut | None = None
    exceptions: list[ExceptionOut] = []
    emails: list[EmailOut] = []
    approvals: list[ApprovalOut] = []
    audit: list[AuditOut] = []
    pending_action: dict[str, Any] | None = None
    actions: list[ActionOption] = []
    # True while the graph works on the invoice; the page looks again until it is false.
    processing: bool = False


class LineIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    description: Text = None
    qty: Number = None
    unit_price: Number = None
    line_total: Number = None


class FieldsIn(BaseModel):
    """Only the fields that are sent change. confirmed_fields: checked and right as they are."""

    model_config = ConfigDict(extra="forbid")

    vendor_name: Text = None
    vendor_tax_id: Text = None
    invoice_number: Text = None
    invoice_date: date | None = None
    due_date: date | None = None
    po_number: Text = None
    currency: Text = None
    subtotal: Number = None
    tax: Number = None
    total: Number = None
    lines: list[LineIn] | None = Field(default=None, max_length=200)
    confirmed_fields: list[Literal[*EDITABLE_FIELDS, "lines"]] = []  # type: ignore[valid-type]


class DecisionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal["accept", "dispute", "reject", "approve", "send", "discard"]
    reason: str | None = Field(default=None, max_length=2000)
    comment: str | None = Field(default=None, max_length=2000)


class EmailEdit(BaseModel):
    model_config = ConfigDict(extra="forbid")

    subject: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=4000)


class Accepted(BaseModel):
    status: Literal["accepted"] = "accepted"
    waiting_for: str | None = None


class ExceptionQueueItem(BaseModel):
    invoice: InvoiceSummary
    exceptions: list[ExceptionOut]
    actions: list[ActionOption]


class ApprovalQueueItem(BaseModel):
    invoice: InvoiceSummary
    allowed: bool
    reason: str | None
    approvals: int

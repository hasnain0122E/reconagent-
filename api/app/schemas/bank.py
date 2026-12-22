"""Bank statements, lines and the reconciliation report (spec 07)."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field


class StatementOut(BaseModel):
    id: uuid.UUID
    filename: str
    row_count: int
    created_at: datetime
    counts: dict[str, int] = {}  # lines per status
    processing: bool = False  # the graph is still matching; decisions wait for it


class InvoiceBrief(BaseModel):
    id: uuid.UUID
    invoice_number: str | None
    vendor: str | None
    total: Decimal | None
    due_date: date | None
    status: str


class MatchOption(BaseModel):
    invoice_ids: list[uuid.UUID]
    kind: str  # reference, date_window, combined or ai
    reason: str
    invoices: list[InvoiceBrief]
    total: Decimal


class BankLineOut(BaseModel):
    id: uuid.UUID
    txn_date: date
    amount: Decimal
    reference: str | None
    counterparty: str | None
    status: str
    source: Literal["code", "ai"] | None = None  # who found the match or suggestion
    options: list[MatchOption] = []
    matched: list[InvoiceBrief] = []
    rejected: bool = False


class StatementDetail(StatementOut):
    waiting: bool = False  # paused for decisions on suggested lines
    lines: list[BankLineOut]


class ConfirmIn(BaseModel):
    # Which suggested option; may be left out when there is only one.
    invoice_ids: list[uuid.UUID] | None = Field(default=None, max_length=6)


class RejectIn(BaseModel):
    reason: str = Field(default="", max_length=500)


class UnpaidInvoice(InvoiceBrief):
    approved_on: date | None
    days_waiting: int


class UnmatchedDebit(BaseModel):
    id: uuid.UUID
    statement_id: uuid.UUID
    txn_date: date
    amount: Decimal
    reference: str | None
    counterparty: str | None


class ReconciliationReport(BaseModel):
    """R-34: what still needs a look."""

    unmatched_debits: list[UnmatchedDebit]
    unpaid_approved: list[UnpaidInvoice]
    unpaid_after_days: int
    lines_by_status: dict[str, int]
    invoices_by_status: dict[str, int]

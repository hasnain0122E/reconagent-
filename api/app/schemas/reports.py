"""Report responses (spec 08). Money stays Decimal; JSON carries it as a string."""

import uuid
from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel


class AgingBucket(BaseModel):
    bucket: str
    count: int
    amount: Decimal


class MonthCount(BaseModel):
    month: str
    count: int


class UrgentInvoice(BaseModel):
    id: uuid.UUID
    invoice_number: str | None
    vendor: str
    total: Decimal | None
    due_date: date | None
    status: str


class Dashboard(BaseModel):
    """R-36."""

    counts_by_status: dict[str, int]
    exceptions_by_reason: dict[str, int]
    exception_days: int
    aging: list[AgingBucket]
    avg_cycle_hours: Decimal | None
    touchless_matched: int
    touchless_extracted: int
    touchless_rate: Decimal | None
    ai_cost_month: Decimal
    ai_budget_month: Decimal
    monthly_volume: list[MonthCount]
    urgent: list[UrgentInvoice]


class AgingRow(BaseModel):
    id: uuid.UUID
    invoice_number: str | None
    vendor: str
    status: str
    total: Decimal | None
    due_date: date
    days_overdue: int
    bucket: str


class ExceptionRow(BaseModel):
    vendor: str
    reason_code: str
    count: int


class VendorRow(BaseModel):
    vendor: str
    invoices: int
    amount: Decimal
    exceptions: int
    paid: int
    disputed: int
    months: int


class CostRow(BaseModel):
    month: str
    agent: str
    model: str
    runs: int
    tokens_in: int
    tokens_out: int
    cost_usd: Decimal


class AgentRunRow(BaseModel):
    id: uuid.UUID
    agent: str
    model: str
    graph: str | None
    status: str
    invoice_id: uuid.UUID | None
    tokens_in: int
    tokens_out: int
    cost_usd: Decimal
    steps: int
    trace_url: str | None
    started_at: datetime
    ended_at: datetime | None

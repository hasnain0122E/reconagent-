"""What the invoice graph keeps between steps. The database stays the source of truth."""

import operator
from typing import Annotated, Any, TypedDict


class InvoiceState(TypedDict, total=False):
    invoice_id: str
    user_id: str  # who uploaded it; the agents' tools run with this user's role (G-10)
    text: str  # document text, bank numbers already masked (G-03)
    scan_confidence: float
    extract: dict[str, Any] | None
    extract_attempts: int
    problem: str  # what was wrong with the last extraction, for the retry (R-05)
    vendor_id: str | None
    match_result: dict[str, Any] | None
    reason_codes: list[str]
    analysis: dict[str, Any] | None
    email_draft_id: str | None
    human_decision: dict[str, Any] | None
    restart: bool  # a person changed the data of a finished invoice: check it again
    tokens_used: int
    cost_usd: str  # Decimal as text
    step_count: int  # since the last human action (G-14)
    errors: Annotated[list[str], operator.add]

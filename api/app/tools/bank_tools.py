"""Tools of the Reconciliation Assistant (G-09). Each checks the role and is audited (G-10).

The assistant can look at candidates and propose; code checks every proposal, and a proposal can
only ever become `suggested`. Confirming stays with a person (R-35).
"""

import uuid
from dataclasses import dataclass, field
from typing import Any

from langchain_core.tools import BaseTool, tool
from pydantic_core import to_jsonable_python
from sqlalchemy import select

from app.domain.vendors import name_score
from app.guardrails.grounding import ungrounded
from app.models import BankTransaction, Invoice, Vendor
from app.models.enums import ActorType, BankTxnStatus, InvoiceStatus
from app.services import audit
from app.services.reconciliation import CONFIRMERS, MatchRefused, suggest_from_ai
from app.tools.context import ToolContext

AGENT = "reconciliation"
VENDOR_SCORE = 80  # spec 07: vendor name similar to the counterparty
MAX_CANDIDATES = 10


@dataclass
class BankToolState:
    """What one assistant run may touch: the lines of one statement, and what it has seen."""

    statement_id: uuid.UUID
    candidates: dict[uuid.UUID, list[dict[str, Any]]] = field(default_factory=dict)
    accepted: set[uuid.UUID] = field(default_factory=set)
    refused: list[str] = field(default_factory=list)


async def _txn(context: ToolContext, state: BankToolState, txn_id: uuid.UUID) -> BankTransaction:
    txn = await context.session.get(BankTransaction, txn_id)
    if txn is None or txn.statement_id != state.statement_id:
        raise MatchRefused("No such bank line in this statement")
    return txn


async def candidate_invoices(context: ToolContext, txn: BankTransaction) -> list[dict[str, Any]]:
    """Code pre-filter: exactly the amount, from a vendor whose name is like the counterparty."""
    rows = await context.session.execute(
        select(Invoice, Vendor.name)
        .join(Vendor, Vendor.id == Invoice.vendor_id)
        .where(Invoice.status == InvoiceStatus.APPROVED_FOR_PAYMENT, Invoice.total == -txn.amount)
        .order_by(Invoice.due_date.nulls_last())
    )
    counterparty = txn.counterparty or ""
    found = [
        {
            "invoice_id": invoice.id,
            "invoice_number": invoice.invoice_number,
            "vendor": vendor_name,
            "total": invoice.total,
            "due_date": invoice.due_date,
        }
        for invoice, vendor_name in rows
        if counterparty and name_score(vendor_name, counterparty) >= VENDOR_SCORE
    ]
    return to_jsonable_python(found[:MAX_CANDIDATES])


async def find_candidate_invoices(
    context: ToolContext, state: BankToolState, bank_txn_id: uuid.UUID
) -> dict[str, Any]:
    await context.authorize("find_candidate_invoices", {"bank_txn_id": bank_txn_id}, *CONFIRMERS)
    try:
        txn = await _txn(context, state, bank_txn_id)
    except MatchRefused as exc:
        return {"error": str(exc)}
    found = await candidate_invoices(context, txn)
    state.candidates[txn.id] = found
    result = {
        "bank_txn_id": str(txn.id),
        "amount": str(txn.amount),
        "counterparty": txn.counterparty,
        "candidates": found,
    }
    context.results.append({"tool": "find_candidate_invoices", "result": result})
    return result


def _reason(reason: str, context: ToolContext) -> str:
    """G-06: a reason that quotes numbers nobody gave the assistant is replaced by code's own."""
    reason = reason.strip()[:500]
    if not reason or ungrounded(reason, context.results):
        return "Suggested by the assistant: same amount, vendor name like the counterparty"
    return reason


async def propose_payment_match(
    context: ToolContext,
    state: BankToolState,
    bank_txn_id: uuid.UUID,
    invoice_ids: list[uuid.UUID],
    reason: str,
) -> dict[str, Any]:
    args = {"bank_txn_id": bank_txn_id, "invoice_ids": invoice_ids}
    await context.authorize("propose_payment_match", args, *CONFIRMERS)
    try:
        txn = await _txn(context, state, bank_txn_id)
        if txn.status != BankTxnStatus.UNMATCHED:
            raise MatchRefused("This line is not waiting for a match")
        await suggest_from_ai(context.session, txn, invoice_ids, _reason(reason, context), AGENT)
    except MatchRefused as exc:
        state.refused.append(f"{bank_txn_id}: {exc}")
        await _log_refusal(context, bank_txn_id, invoice_ids, str(exc))
        return {"accepted": False, "problem": str(exc)}
    state.accepted.add(txn.id)
    return {"accepted": True, "status": "suggested", "note": "A person will confirm or reject it"}


async def _log_refusal(
    context: ToolContext, txn_id: uuid.UUID, invoice_ids: list[uuid.UUID], problem: str
) -> None:
    await audit.log(
        context.session,
        ActorType.AGENT,
        AGENT,
        "bank_transaction",
        txn_id,
        "bank.suggestion_refused",
        after={"invoice_ids": invoice_ids, "problem": problem},
    )


def reconciliation_tools(context: ToolContext, state: BankToolState) -> list[BaseTool]:
    @tool("find_candidate_invoices")
    async def find(bank_txn_id: uuid.UUID) -> dict[str, Any]:
        """Approved invoices with exactly this bank line's amount, from a vendor whose name is
        like the line's counterparty."""
        async with context.lock:
            return await find_candidate_invoices(context, state, bank_txn_id)

    @tool("propose_payment_match")
    async def propose(bank_txn_id: uuid.UUID, invoice_ids: list[uuid.UUID], reason: str) -> dict:
        """Propose that this bank line paid these invoices. Code checks the amounts; a person
        confirms. The answer says whether the proposal was accepted as a suggestion."""
        async with context.lock:
            return await propose_payment_match(context, state, bank_txn_id, invoice_ids, reason)

    return [find, propose]

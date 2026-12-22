"""Bank lines and invoices: code decides every match; a person confirms all but exact ones.

`matched` is written in two places only: the code pass for a unique exact amount + reference
(R-32 first pass), and `confirm()` after a person's decision (R-35). AI can only suggest.
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Literal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.reconciliation import (
    BankLine,
    Candidate,
    LineOutcome,
    MatchKind,
    PayableInvoice,
    payment_match_problem,
    reconcile_line,
)
from app.models import Approval, BankTransaction, Invoice, User, Vendor
from app.models.enums import ActorType, ApprovalDecision, BankTxnStatus, InvoiceStatus, Role
from app.services import audit
from app.services.matching_service import SYSTEM, Actor, transition_status
from app.services.settings import get_rule_settings

CONFIRMERS = (Role.APPROVER, Role.MANAGER)  # "confirm bank matches" (roles table)
Source = Literal["code", "ai"]


class MatchRefused(Exception):
    """A match that may not be saved. The message says why, in plain words."""


def line_of(txn: BankTransaction) -> BankLine:
    return BankLine(txn.txn_date, txn.amount, txn.reference or "", txn.counterparty or "")


async def payable_invoices(
    session: AsyncSession, ids: Sequence[uuid.UUID] | None = None
) -> list[PayableInvoice]:
    """Invoices approved for payment, with the day of their last approval."""
    approved_at = (
        select(Approval.invoice_id, func.max(Approval.created_at).label("at"))
        .where(Approval.decision == ApprovalDecision.APPROVE)
        .group_by(Approval.invoice_id)
        .subquery()
    )
    query = (
        select(Invoice, Vendor.name, approved_at.c.at)
        .join(Vendor, Vendor.id == Invoice.vendor_id)
        .outerjoin(approved_at, approved_at.c.invoice_id == Invoice.id)
        .where(Invoice.status == InvoiceStatus.APPROVED_FOR_PAYMENT, Invoice.total.is_not(None))
        .order_by(Invoice.created_at)
    )
    if ids is not None:
        query = query.where(Invoice.id.in_(ids))
    rows = await session.execute(query)
    return [
        PayableInvoice(
            id=invoice.id,
            vendor_id=invoice.vendor_id,
            vendor_name=vendor_name,
            invoice_number=invoice.invoice_number or "",
            total=invoice.total,
            due_date=invoice.due_date,
            approved_on=at.date() if at else None,
        )
        for invoice, vendor_name, at in rows
    ]


def _money(value: Decimal) -> str:
    return f"{value:,.2f}"


def code_reason(candidate: Candidate, invoices: dict[uuid.UUID, PayableInvoice]) -> str:
    chosen = [invoices[i] for i in candidate.invoice_ids]
    if candidate.kind == MatchKind.REFERENCE:
        return f"Same amount, and the reference names {chosen[0].invoice_number} or its vendor"
    if candidate.kind == MatchKind.DATE_WINDOW:
        return "Same amount, paid close to the invoice's approval or due date"
    total = sum((i.total for i in chosen), Decimal(0))
    numbers = ", ".join(i.invoice_number for i in chosen)
    return f"{len(chosen)} invoices of one vendor add up to exactly {_money(total)}: {numbers}"


def _option(candidate: Candidate, invoices: dict[uuid.UUID, PayableInvoice]) -> dict[str, Any]:
    return {
        "invoice_ids": [str(i) for i in candidate.invoice_ids],
        "kind": str(candidate.kind),
        "reason": code_reason(candidate, invoices),
    }


async def _mark_paid(
    session: AsyncSession, invoice_ids: Sequence[uuid.UUID], txn: BankTransaction, actor: Actor
) -> None:
    """R-35, through transition_status() so each invoice gets its own audit row."""
    for invoice_id in invoice_ids:
        invoice = await session.get_one(Invoice, invoice_id)
        await transition_status(
            session,
            invoice,
            InvoiceStatus.PAID,
            actor,
            action="invoice.paid",
            details={"bank_txn_id": str(txn.id), "amount": str(-txn.amount)},
        )


async def code_pass(session: AsyncSession, statement_id: uuid.UUID) -> dict[str, int]:
    """R-32 and R-33 for every unmatched line of the statement. Returns counts per outcome."""
    settings = await get_rule_settings(session)
    txns = await session.scalars(
        select(BankTransaction)
        .where(
            BankTransaction.statement_id == statement_id,
            BankTransaction.status == BankTxnStatus.UNMATCHED,
            BankTransaction.suggestion.is_(None),  # a line a person already rejected stays so
        )
        .order_by(BankTransaction.txn_date, BankTransaction.id)
    )
    pool = await payable_invoices(session)
    counts = {str(outcome): 0 for outcome in LineOutcome}
    for txn in txns.all():
        by_id = {invoice.id: invoice for invoice in pool}
        result = reconcile_line(line_of(txn), pool, settings)
        counts[str(result.outcome)] += 1
        if result.outcome == LineOutcome.UNMATCHED:
            continue
        options = [_option(candidate, by_id) for candidate in result.candidates]
        txn.suggestion = {"source": "code", "options": options}
        if result.outcome == LineOutcome.MATCHED:
            chosen = result.candidates[0].invoice_ids
            txn.status, txn.matched_invoice_ids = BankTxnStatus.MATCHED, list(chosen)
            await _mark_paid(session, chosen, txn, SYSTEM)
            await _log(session, SYSTEM, txn, "bank.matched", {"invoice_ids": chosen})
            pool = [invoice for invoice in pool if invoice.id not in chosen]  # paid once only
        else:
            txn.status = BankTxnStatus.SUGGESTED
            await _log(session, SYSTEM, txn, "bank.suggested", {"options": options})
    await session.flush()
    return counts


async def _log(
    session: AsyncSession, actor: Actor, txn: BankTransaction, action: str, after: dict[str, Any]
) -> None:
    await audit.log(session, actor.type, actor.id, "bank_transaction", txn.id, action, after=after)


async def check_match(
    session: AsyncSession, txn: BankTransaction, invoice_ids: Sequence[uuid.UUID]
) -> list[PayableInvoice]:
    """The invoices, if they can be what this line paid; MatchRefused otherwise."""
    if not invoice_ids:
        raise MatchRefused("No invoices were chosen")
    found = {invoice.id: invoice for invoice in await payable_invoices(session, invoice_ids)}
    for invoice_id in invoice_ids:
        if invoice_id not in found:
            raise MatchRefused(f"Invoice {invoice_id} is not approved for payment")
    chosen = [found[invoice_id] for invoice_id in invoice_ids]
    if problem := payment_match_problem(txn.amount, chosen):
        raise MatchRefused(problem)
    return chosen


async def suggest_from_ai(
    session: AsyncSession,
    txn: BankTransaction,
    invoice_ids: Sequence[uuid.UUID],
    reason: str,
    agent: str,
) -> None:
    """An assistant's proposal, saved as `suggested` only after the same check as any match."""
    if txn.status != BankTxnStatus.UNMATCHED or txn.amount >= 0:
        raise MatchRefused("This line is not waiting for a match")
    await check_match(session, txn, invoice_ids)
    option = {"invoice_ids": [str(i) for i in invoice_ids], "kind": "ai", "reason": reason}
    txn.status, txn.suggestion = BankTxnStatus.SUGGESTED, {"source": "ai", "options": [option]}
    actor = Actor(ActorType.AGENT, agent)
    await _log(session, actor, txn, "bank.suggested", {"options": [option]})
    await session.flush()


@dataclass(frozen=True)
class BankDecision:
    """What a person decided about one suggested line. Built by the API from the request."""

    txn_id: uuid.UUID
    action: Literal["confirm", "reject"]
    user_id: uuid.UUID
    invoice_ids: tuple[uuid.UUID, ...] = ()
    reason: str = ""

    def value(self) -> dict[str, Any]:
        return {
            "txn_id": str(self.txn_id),
            "action": self.action,
            "user_id": str(self.user_id),
            "invoice_ids": [str(i) for i in self.invoice_ids],
            "reason": self.reason,
        }

    @classmethod
    def from_value(cls, value: dict[str, Any]) -> "BankDecision":
        return cls(
            txn_id=uuid.UUID(value["txn_id"]),
            action=value["action"],
            user_id=uuid.UUID(value["user_id"]),
            invoice_ids=tuple(uuid.UUID(i) for i in value.get("invoice_ids", [])),
            reason=value.get("reason", ""),
        )


def options_of(txn: BankTransaction) -> list[tuple[uuid.UUID, ...]]:
    return [
        tuple(uuid.UUID(i) for i in option["invoice_ids"])
        for option in (txn.suggestion or {}).get("options", [])
    ]


async def check_decision(
    session: AsyncSession, statement_id: uuid.UUID, decision: BankDecision
) -> BankTransaction:
    """G-11: who decides, on which line, and whether the match still holds. Checked again on
    resume, because time passes between the request and the graph step."""
    user = await session.get(User, decision.user_id)
    if user is None or not user.is_active or user.role not in CONFIRMERS:
        raise MatchRefused("Your role cannot confirm bank matches")
    txn = await session.get(BankTransaction, decision.txn_id, populate_existing=True)
    if txn is None or txn.statement_id != statement_id:
        raise MatchRefused("No such bank line in this statement")
    if txn.status != BankTxnStatus.SUGGESTED:
        raise MatchRefused("This line has no suggestion waiting for a decision")
    if decision.action == "confirm":
        if set(decision.invoice_ids) not in [set(option) for option in options_of(txn)]:
            raise MatchRefused("Choose one of the suggested matches")
        await check_match(session, txn, decision.invoice_ids)
    return txn


async def apply_decision(
    session: AsyncSession, statement_id: uuid.UUID, decision: BankDecision
) -> BankTransaction:
    txn = await check_decision(session, statement_id, decision)
    actor = Actor(ActorType.USER, decision.user_id)
    if decision.action == "confirm":
        txn.status, txn.matched_invoice_ids = BankTxnStatus.MATCHED, list(decision.invoice_ids)
        await _mark_paid(session, decision.invoice_ids, txn, actor)
        await _log(
            session, actor, txn, "bank.match_confirmed", {"invoice_ids": decision.invoice_ids}
        )
    else:
        txn.status = BankTxnStatus.UNMATCHED
        txn.suggestion = {
            **(txn.suggestion or {}),
            "rejected": True,
            "reject_reason": decision.reason,
        }
        await _log(session, actor, txn, "bank.match_rejected", {"reason": decision.reason})
    await session.flush()
    return txn


async def suggested_ids(session: AsyncSession, statement_id: uuid.UUID) -> list[uuid.UUID]:
    rows = await session.scalars(
        select(BankTransaction.id).where(
            BankTransaction.statement_id == statement_id,
            BankTransaction.status == BankTxnStatus.SUGGESTED,
        )
    )
    return list(rows.all())

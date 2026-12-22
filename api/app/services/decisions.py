"""Human decisions on an invoice. The graph calls these after interrupt() resumes (G-11).

Each re-reads the database and checks again, because time passed since the person clicked.
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.approvals import ApprovalInvoice, ApprovalUser, PriorApproval, can_approve
from app.domain.decisions import check_decision
from app.models import Approval, Invoice, InvoiceException, MatchResultRow, User, Vendor
from app.models.enums import ActorType, ApprovalDecision, InvoiceStatus
from app.services import audit
from app.services.emails import sent_count
from app.services.matching_service import Actor, transition_status
from app.services.settings import get_rule_settings


class DecisionRefused(Exception):
    """Shown to the user. The invoice keeps waiting."""


@dataclass(frozen=True)
class HumanDecision:
    action: str
    user_id: uuid.UUID
    reason: str | None = None
    comment: str | None = None

    @classmethod
    def from_value(cls, value: dict[str, Any]) -> "HumanDecision":
        return cls(
            action=value["action"],
            user_id=uuid.UUID(str(value["user_id"])),
            reason=value.get("reason"),
            comment=value.get("comment"),
        )

    @property
    def actor(self) -> Actor:
        return Actor(ActorType.USER, self.user_id)


async def latest_reason_codes(session: AsyncSession, invoice_id: uuid.UUID) -> list[str]:
    query = (
        select(MatchResultRow.reason_codes)
        .where(MatchResultRow.invoice_id == invoice_id)
        .order_by(MatchResultRow.created_at.desc())
        .limit(1)
    )
    return list(await session.scalar(query) or [])


async def check_human_decision(
    session: AsyncSession, invoice: Invoice, waiting_for: str, decision: HumanDecision
) -> None:
    """Raise DecisionRefused when this person may not take this decision now."""
    user = await session.get(User, decision.user_id)
    if user is None or not user.is_active:
        raise DecisionRefused("Unknown or inactive user")
    settings = await get_rule_settings(session)
    problem = check_decision(
        waiting_for,
        decision.action,
        user.role,
        await latest_reason_codes(session, invoice.id),
        decision.reason,
        await sent_count(session, invoice.id),
        settings.max_dispute_emails,
    )
    if problem:
        raise DecisionRefused(problem)
    if waiting_for == "payment_approval" and decision.action == "approve":
        verdict = await approval_verdict(session, invoice, user)
        if not verdict.allowed:
            raise DecisionRefused(verdict.reason)


async def approval_verdict(session: AsyncSession, invoice: Invoice, user: User):
    settings = await get_rule_settings(session)
    hold_until = None
    if invoice.vendor_id:
        hold_until = await session.scalar(
            select(Vendor.hold_until).where(Vendor.id == invoice.vendor_id)
        )
    priors = await session.execute(
        select(Approval.approver_id, Approval.decision).where(Approval.invoice_id == invoice.id)
    )
    return can_approve(
        ApprovalUser(user.id, user.role, user.approval_limit),
        ApprovalInvoice(
            invoice.total, invoice.status, invoice.uploaded_by, invoice.last_edited_by, hold_until
        ),
        [PriorApproval(approver_id, decision) for approver_id, decision in priors],
        settings,
    )


async def resolve_open_exceptions(
    session: AsyncSession, invoice_id: uuid.UUID, resolution: str, user_id: uuid.UUID | None
) -> None:
    await session.execute(
        update(InvoiceException)
        .where(InvoiceException.invoice_id == invoice_id, InvoiceException.resolved_at.is_(None))
        .values(resolution=resolution, resolved_by=user_id, resolved_at=datetime.now(UTC))
    )


async def accept_exception(
    session: AsyncSession, invoice: Invoice, decision: HumanDecision
) -> None:
    """R-22: a manager accepts the difference with a written reason; it goes to approval."""
    invoice.accepted_by = decision.user_id
    invoice.accept_reason = decision.reason
    await resolve_open_exceptions(session, invoice.id, "accepted", decision.user_id)
    await transition_status(
        session,
        invoice,
        InvoiceStatus.PENDING_APPROVAL,
        decision.actor,
        action="invoice.exception_accepted",
        details={"reason": decision.reason},
    )


async def reject_invoice(session: AsyncSession, invoice: Invoice, decision: HumanDecision) -> None:
    await resolve_open_exceptions(session, invoice.id, "rejected", decision.user_id)
    await transition_status(
        session,
        invoice,
        InvoiceStatus.REJECTED,
        decision.actor,
        action="invoice.rejected",
        details={"comment": decision.comment},
    )


async def record_approval(session: AsyncSession, invoice: Invoice, decision: HumanDecision) -> bool:
    """R-28 to R-30, SD-1, SD-2. True = fully approved; False = a second approval must follow."""
    user = await session.get_one(User, decision.user_id)
    verdict = await approval_verdict(session, invoice, user)
    if not verdict.allowed:
        raise DecisionRefused(verdict.reason)
    session.add(
        Approval(
            invoice_id=invoice.id,
            approver_id=user.id,
            level=verdict.level,
            decision=ApprovalDecision.APPROVE,
            comment=decision.comment,
        )
    )
    await audit.log(
        session,
        ActorType.USER,
        user.id,
        "invoice",
        invoice.id,
        "invoice.approval",
        after={"level": verdict.level, "needs_second": verdict.needs_second},
    )
    if verdict.needs_second:
        return False
    await transition_status(
        session,
        invoice,
        InvoiceStatus.APPROVED_FOR_PAYMENT,
        decision.actor,
        action="invoice.approved",
    )
    return True


async def reject_payment(session: AsyncSession, invoice: Invoice, decision: HumanDecision) -> None:
    session.add(
        Approval(
            invoice_id=invoice.id,
            approver_id=decision.user_id,
            level=1,
            decision=ApprovalDecision.REJECT,
            comment=decision.comment,
        )
    )
    await reject_invoice(session, invoice, decision)


async def log_refusal(
    session: AsyncSession, invoice_id: uuid.UUID, decision: HumanDecision, why: str
) -> None:
    await audit.log(
        session,
        ActorType.USER,
        decision.user_id,
        "invoice",
        invoice_id,
        "decision.refused",
        after={"action": decision.action, "why": why},
    )

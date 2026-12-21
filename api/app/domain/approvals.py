"""R-28, R-29 and separation of duties (SD-1 to SD-3): who may approve what."""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal

from app.models.enums import ApprovalDecision, InvoiceStatus, Role
from app.schemas.settings import RuleSettings


@dataclass(frozen=True)
class ApprovalUser:
    id: uuid.UUID
    role: str
    approval_limit: Decimal | None = None  # set on the user; wins over the general setting


@dataclass(frozen=True)
class ApprovalInvoice:
    total: Decimal | None
    status: str
    uploaded_by: uuid.UUID | None = None
    last_edited_by: uuid.UUID | None = None
    vendor_hold_until: datetime | None = None


@dataclass(frozen=True)
class PriorApproval:
    approver_id: uuid.UUID
    decision: str


@dataclass(frozen=True)
class Decision:
    allowed: bool
    reason: str = ""
    needs_second: bool = False  # allowed, but another approval must follow
    level: int = 1


def approval_limit_for(user: ApprovalUser, settings: RuleSettings) -> Decimal | None:
    """Highest amount this user may approve alone. None = no limit; 0 = cannot approve."""
    if user.role == Role.MANAGER:
        return None
    if user.role == Role.APPROVER:
        return settings.approver_limit if user.approval_limit is None else user.approval_limit
    return Decimal(0)


def can_approve(
    user: ApprovalUser,
    invoice: ApprovalInvoice,
    prior_approvals: Sequence[PriorApproval],
    settings: RuleSettings,
    now: datetime | None = None,
) -> Decision:
    def deny(reason: str) -> Decision:
        return Decision(allowed=False, reason=reason)

    if user.role not in (Role.APPROVER, Role.MANAGER):
        return deny("Your role cannot approve invoices")
    # R-28. PENDING_APPROVAL is only reached from MATCHED or a manager-accepted exception.
    if invoice.status not in (InvoiceStatus.MATCHED, InvoiceStatus.PENDING_APPROVAL):
        return deny("Only matched or manager-accepted invoices can be approved")
    if invoice.total is None or invoice.total < 0:
        return deny("This invoice has no amount to pay")
    if user.id == invoice.uploaded_by:  # SD-1
        return deny("You uploaded this invoice")
    if user.id == invoice.last_edited_by:  # SD-1
        return deny("You edited this invoice")
    if invoice.vendor_hold_until and invoice.vendor_hold_until > (now or datetime.now(UTC)):
        return deny("Vendor bank details changed recently; payments are on hold")  # SD-3

    approved_by = {
        prior.approver_id for prior in prior_approvals if prior.decision == ApprovalDecision.APPROVE
    }
    if user.id in approved_by:
        return deny("You already approved this invoice")

    if invoice.total > settings.dual_approval_over:  # SD-2: approver first, then manager
        if not approved_by:
            if user.role != Role.APPROVER:
                return deny("An approver has to approve this invoice first")
            return Decision(allowed=True, needs_second=True, level=1)
        if user.role != Role.MANAGER:
            return deny("The second approval has to come from a manager")
        return Decision(allowed=True, level=2)

    limit = approval_limit_for(user, settings)
    if limit is not None and invoice.total > limit:  # R-29
        return deny(f"Over your ${limit:,.2f} limit".replace(".00 ", " "))
    return Decision(allowed=True)

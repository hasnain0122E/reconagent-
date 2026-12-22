"""The approval queue: invoices waiting for payment approval, with what this user may do."""

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import func, select

from app.auth.deps import SessionDep, require_roles
from app.domain.decisions import PAYMENT_ACTIONS
from app.models import Approval, Invoice, User, Vendor
from app.models.enums import InvoiceStatus
from app.schemas.workflow import ApprovalQueueItem, summary
from app.services.decisions import approval_verdict

router = APIRouter(prefix="/approvals", tags=["approvals"])
Approver = Annotated[User, Depends(require_roles(*PAYMENT_ACTIONS["approve"]))]
LIMIT = 200


@router.get("")
async def approval_queue(user: Approver, session: SessionDep) -> list[ApprovalQueueItem]:
    """Every invoice waiting for approval. `allowed` and `reason` use the rules of R-28/R-29/SD."""
    approvals = (
        select(func.count())
        .where(Approval.invoice_id == Invoice.id)
        .correlate(Invoice)
        .scalar_subquery()
    )
    rows = await session.execute(
        select(Invoice, Vendor.name, approvals)
        .outerjoin(Vendor, Vendor.id == Invoice.vendor_id)
        .where(Invoice.status == InvoiceStatus.PENDING_APPROVAL)
        .order_by(Invoice.is_urgent.desc(), Invoice.due_date.asc().nulls_last(), Invoice.id)
        .limit(LIMIT)
    )
    items = []
    for invoice, name, count in rows.all():
        verdict = await approval_verdict(session, invoice, user)
        items.append(
            ApprovalQueueItem(
                invoice=summary(invoice, name),
                allowed=verdict.allowed,
                reason=verdict.reason,
                approvals=count,
            )
        )
    return items

from typing import Annotated

from fastapi import APIRouter, Query
from sqlalchemy import select

from app.auth.deps import CurrentUser, SessionDep
from app.graphs import runtime
from app.models import Invoice, InvoiceException, Vendor
from app.models.enums import InvoiceStatus
from app.schemas.workflow import ExceptionOut, ExceptionQueueItem, summary
from app.services.workflow import action_options

router = APIRouter(prefix="/exceptions", tags=["exceptions"])


@router.get("/queue")
async def exception_queue(
    user: CurrentUser,
    session: SessionDep,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
) -> list[ExceptionQueueItem]:
    """Invoices with open exceptions: urgent first, then by due date (R-31)."""
    rows = (
        await session.execute(
            select(Invoice, Vendor.name)
            .outerjoin(Vendor, Vendor.id == Invoice.vendor_id)
            .where(Invoice.status == InvoiceStatus.EXCEPTION)
            .order_by(
                Invoice.is_urgent.desc(), Invoice.due_date.asc().nulls_last(), Invoice.created_at
            )
            .limit(limit)
        )
    ).all()
    ids = [invoice.id for invoice, _ in rows]
    open_rows = await session.scalars(
        select(InvoiceException)
        .where(InvoiceException.invoice_id.in_(ids), InvoiceException.resolved_at.is_(None))
        .order_by(InvoiceException.created_at)
    )
    by_invoice: dict[object, list[ExceptionOut]] = {}
    for row in open_rows:
        by_invoice.setdefault(row.invoice_id, []).append(ExceptionOut.model_validate(row))
    items = []
    for invoice, name in rows:
        pending = await runtime.pending_action(invoice.id)
        items.append(
            ExceptionQueueItem(
                invoice=summary(invoice, name),
                exceptions=by_invoice.get(invoice.id, []),
                actions=await action_options(session, invoice, user, pending),
            )
        )
    return items


@router.get("")
async def list_exceptions(
    _: CurrentUser,
    session: SessionDep,
    resolved: bool = False,
    reason_code: str | None = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> list[ExceptionOut]:
    query = select(InvoiceException).where(
        InvoiceException.resolved_at.is_not(None)
        if resolved
        else InvoiceException.resolved_at.is_(None)
    )
    if reason_code:
        query = query.where(InvoiceException.reason_code == reason_code)
    rows = await session.scalars(query.order_by(InvoiceException.created_at.desc()).limit(limit))
    return [ExceptionOut.model_validate(row) for row in rows]

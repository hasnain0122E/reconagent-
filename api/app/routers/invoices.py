import json
import uuid
from collections.abc import AsyncIterator
from datetime import date
from typing import Annotated
from urllib.parse import quote

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    HTTPException,
    Query,
    Response,
    UploadFile,
    status,
)
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload, undefer

from app.auth.deps import CurrentUser, SessionDep, require_roles
from app.domain.decisions import STAFF
from app.graphs import events, runtime
from app.models import (
    Approval,
    AuditLog,
    EmailDraftRow,
    Invoice,
    InvoiceException,
    InvoiceFile,
    MatchResultRow,
    User,
    Vendor,
)
from app.models.enums import InvoiceStatus
from app.schemas.workflow import (
    Accepted,
    ApprovalOut,
    AuditOut,
    DecisionIn,
    EmailOut,
    ExceptionOut,
    FieldsIn,
    InvoiceDetail,
    InvoicePage,
    LineOut,
    MatchOut,
    summary,
)
from app.services import workflow
from app.services.decisions import DecisionRefused
from app.services.intake import MAX_BYTES, DuplicateFile, RejectedFile, check_file, store_file

router = APIRouter(prefix="/invoices", tags=["invoices"])
Uploader = Annotated[User, Depends(require_roles(*STAFF))]


class UploadOut(BaseModel):
    invoice_id: uuid.UUID  # the first one, for the usual single-file upload
    invoice_ids: list[uuid.UUID]


@router.post("", status_code=status.HTTP_202_ACCEPTED)
async def upload_invoices(
    files: list[UploadFile], user: Uploader, session: SessionDep, background: BackgroundTasks
) -> UploadOut:
    """Store one or more files and process them in the background. All or none are accepted."""
    try:
        # Read one byte past the limit: enough to know it is too large.
        checked = [await check_file(f.filename, await f.read(MAX_BYTES + 1)) for f in files]
        if len({file.sha256 for file in checked}) < len(checked):
            raise RejectedFile("The same file is included more than once")
        invoices = [await store_file(session, file, user.id) for file in checked]
    except RejectedFile as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    except DuplicateFile as exc:
        await session.rollback()
        detail = {
            "code": "DUPLICATE_FILE",
            "message": f"Duplicate file: {exc}",
            "invoice_id": str(exc.invoice_id),
        }
        raise HTTPException(status.HTTP_409_CONFLICT, detail) from exc
    await session.commit()
    for invoice in invoices:
        if invoice.status == InvoiceStatus.RECEIVED:
            runtime.schedule(background, runtime.start_invoice, invoice.id, user.id)
    ids = [invoice.id for invoice in invoices]
    return UploadOut(invoice_id=ids[0], invoice_ids=ids)


@router.get("/{invoice_id}/file", response_class=Response)
async def get_invoice_file(invoice_id: uuid.UUID, _: CurrentUser, session: SessionDep) -> Response:
    query = select(InvoiceFile).where(InvoiceFile.invoice_id == invoice_id)
    file = (await session.scalars(query.options(undefer(InvoiceFile.data)))).one_or_none()
    if file is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No file for this invoice")
    return Response(
        file.data,
        media_type=file.content_type,
        headers={
            "Content-Disposition": f"inline; filename*=UTF-8''{quote(file.filename)}",
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
        },
    )


@router.get("")
async def list_invoices(
    _: CurrentUser,
    session: SessionDep,
    status_: Annotated[list[InvoiceStatus] | None, Query(alias="status")] = None,
    vendor_id: uuid.UUID | None = None,
    urgent: bool | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> InvoicePage:
    conditions = []
    if status_:
        conditions.append(Invoice.status.in_(status_))
    if vendor_id:
        conditions.append(Invoice.vendor_id == vendor_id)
    if urgent is not None:
        conditions.append(Invoice.is_urgent.is_(urgent))
    if date_from:
        conditions.append(Invoice.invoice_date >= date_from)
    if date_to:
        conditions.append(Invoice.invoice_date <= date_to)
    total = await session.scalar(select(func.count()).select_from(Invoice).where(*conditions))
    rows = await session.execute(
        select(Invoice, Vendor.name)
        .outerjoin(Vendor, Vendor.id == Invoice.vendor_id)
        .where(*conditions)
        .order_by(Invoice.is_urgent.desc(), Invoice.created_at.desc(), Invoice.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    items = [summary(inv, name) for inv, name in rows]
    return InvoicePage(items=items, total=total or 0, page=page, page_size=page_size)


async def _invoice(session: SessionDep, invoice_id: uuid.UUID) -> Invoice:
    query = select(Invoice).where(Invoice.id == invoice_id).options(selectinload(Invoice.lines))
    invoice = (await session.scalars(query.execution_options(populate_existing=True))).one_or_none()
    if invoice is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Invoice not found")
    return invoice


async def _all[T](session: SessionDep, model: type[T], invoice_id: uuid.UUID, order) -> list[T]:
    query = select(model).where(model.invoice_id == invoice_id).order_by(order)  # type: ignore[attr-defined]
    return list(await session.scalars(query))


@router.get("/{invoice_id}")
async def get_invoice(
    invoice_id: uuid.UUID, user: CurrentUser, session: SessionDep
) -> InvoiceDetail:
    invoice = await _invoice(session, invoice_id)
    vendor_name = None
    if invoice.vendor_id:
        vendor_name = await session.scalar(
            select(Vendor.name).where(Vendor.id == invoice.vendor_id)
        )
    match = await session.scalar(
        select(MatchResultRow)
        .where(MatchResultRow.invoice_id == invoice_id)
        .order_by(MatchResultRow.created_at.desc())
        .limit(1)
    )
    audit_rows = await session.scalars(
        select(AuditLog)
        .where(AuditLog.entity == "invoice", AuditLog.entity_id == str(invoice_id))
        .order_by(AuditLog.id)
    )
    try:
        pending = await runtime.pending_action(invoice_id)
        processing = await runtime.is_running(invoice_id)
    except runtime.GraphNotReady:
        pending, processing = None, False
    base = InvoiceDetail.model_validate(invoice, from_attributes=True).model_dump(
        exclude={
            "lines",
            "match_result",
            "exceptions",
            "emails",
            "approvals",
            "audit",
            "actions",
            "processing",
        }
    )
    return InvoiceDetail(
        **base | {"vendor_name": vendor_name or invoice.vendor_name, "pending_action": pending},
        lines=[LineOut.model_validate(line) for line in invoice.lines],
        match_result=MatchOut.model_validate(match) if match else None,
        exceptions=[
            ExceptionOut.model_validate(row)
            for row in await _all(
                session, InvoiceException, invoice_id, InvoiceException.created_at
            )
        ],
        emails=[
            EmailOut.model_validate(row)
            for row in await _all(session, EmailDraftRow, invoice_id, EmailDraftRow.created_at)
        ],
        approvals=[
            ApprovalOut.model_validate(row)
            for row in await _all(session, Approval, invoice_id, Approval.created_at)
        ],
        audit=[AuditOut.model_validate(row) for row in audit_rows],
        actions=await workflow.action_options(session, invoice, user, pending),
        processing=processing,
    )


def _conflict(exc: Exception) -> HTTPException:
    return HTTPException(status.HTTP_409_CONFLICT, str(exc))


@router.patch("/{invoice_id}/fields", status_code=status.HTTP_202_ACCEPTED)
async def edit_invoice_fields(
    invoice_id: uuid.UUID,
    fields: FieldsIn,
    user: Uploader,
    session: SessionDep,
    background: BackgroundTasks,
) -> Accepted:
    """Correct or confirm fields; the invoice is then checked again."""
    invoice = await _invoice(session, invoice_id)
    try:
        await workflow.edit_fields(session, invoice, fields, user, background)
    except workflow.Conflict as exc:
        raise _conflict(exc) from exc
    return Accepted(waiting_for="exception_decision")


@router.post("/{invoice_id}/decision", status_code=status.HTTP_202_ACCEPTED)
async def decide(
    invoice_id: uuid.UUID,
    body: DecisionIn,
    user: CurrentUser,
    session: SessionDep,
    background: BackgroundTasks,
) -> Accepted:
    """Accept, dispute or reject an exception; approve or reject payment; send or discard email."""
    invoice = await _invoice(session, invoice_id)
    try:
        kind = await workflow.decide(
            session, invoice, user, body.action, background, body.reason, body.comment
        )
    except workflow.Conflict as exc:
        raise _conflict(exc) from exc
    except DecisionRefused as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, str(exc)) from exc
    return Accepted(waiting_for=kind)


# Statuses of an invoice the graph has not finished or paused yet.
WORKING = (InvoiceStatus.RECEIVED, InvoiceStatus.EXTRACTED, InvoiceStatus.MATCHED)


@router.get("/{invoice_id}/events", response_class=StreamingResponse)
async def invoice_events(
    invoice_id: uuid.UUID, _: CurrentUser, session: SessionDep
) -> StreamingResponse:
    """Server-sent events: one per step. The stream ends when the invoice waits or finishes."""
    invoice_status = (await _invoice(session, invoice_id)).status
    current = {"step": "status", "status": invoice_status, "message": ""}
    # End the transaction now: a stream can stay open for minutes, and Neon closes
    # connections that sit idle inside a transaction. (This expires loaded rows.)
    await session.rollback()
    stream = events.subscribe(invoice_id)
    # Already settled before anyone listened: say so and end, instead of waiting for nothing.
    settled = invoice_status not in WORKING and not await runtime.is_running(invoice_id)

    async def body() -> AsyncIterator[str]:
        yield f"data: {json.dumps(current)}\n\n"
        if settled:
            await stream.aclose()
            final = {"step": "status", "status": "done", "message": invoice_status}
            yield f"data: {json.dumps(final)}\n\n"
            return
        async for event in stream:
            yield ": keep-alive\n\n" if event is None else f"data: {json.dumps(event)}\n\n"

    headers = {"Cache-Control": "no-store", "X-Accel-Buffering": "no"}
    return StreamingResponse(body(), media_type="text/event-stream", headers=headers)

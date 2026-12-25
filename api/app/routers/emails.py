import uuid
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status
from sqlalchemy import select

from app.auth.deps import AnyRole, SessionDep, require_roles
from app.domain.decisions import STAFF
from app.models import EmailDraftRow, Invoice, User
from app.models.enums import EmailStatus, Role
from app.schemas.workflow import Accepted, EmailEdit, EmailOut
from app.services import workflow
from app.services.decisions import DecisionRefused
from app.services.emails import EmailRefused, edit_draft

router = APIRouter(prefix="/emails", tags=["emails"])
Staff = Annotated[User, Depends(require_roles(*STAFF))]
EmailApprover = Annotated[User, Depends(require_roles(Role.APPROVER, Role.MANAGER))]


async def _draft(session: SessionDep, email_id: uuid.UUID) -> EmailDraftRow:
    draft = await session.get(EmailDraftRow, email_id)
    if draft is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Email not found")
    return draft


@router.get("")
async def list_emails(
    _: AnyRole,
    session: SessionDep,
    status_: Annotated[EmailStatus | None, Query(alias="status")] = None,
) -> list[EmailOut]:
    query = select(EmailDraftRow).order_by(EmailDraftRow.created_at.desc()).limit(500)
    if status_:
        query = query.where(EmailDraftRow.status == status_)
    return [EmailOut.model_validate(row) for row in await session.scalars(query)]


@router.put("/{email_id}")
async def update_email(
    email_id: uuid.UUID, body: EmailEdit, user: Staff, session: SessionDep
) -> EmailOut:
    """Rewrite a draft. The email rules apply to people too (G-07)."""
    await _draft(session, email_id)
    try:
        draft = await edit_draft(session, email_id, body.subject, body.body, user.id)
    except EmailRefused as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    await session.commit()
    return EmailOut.model_validate(draft)


@router.post("/{email_id}/approve-send", status_code=status.HTTP_202_ACCEPTED)
async def approve_and_send(
    email_id: uuid.UUID, user: EmailApprover, session: SessionDep, background: BackgroundTasks
) -> Accepted:
    """R-25: an approver approves the draft; the graph then sends it."""
    draft = await _draft(session, email_id)
    if draft.status != EmailStatus.DRAFT:
        message = f"A {draft.status} email cannot be approved; edit it first"
        raise HTTPException(status.HTTP_409_CONFLICT, message)
    invoice = await session.get_one(Invoice, draft.invoice_id)
    try:
        pending = await workflow.waiting_for(invoice.id)
        if not pending or pending.get("draft_id") != str(email_id):
            raise workflow.Conflict("This email is not waiting for approval")
        kind = await workflow.decide(session, invoice, user, "send", background)
    except workflow.Conflict as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    except DecisionRefused as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, str(exc)) from exc
    return Accepted(waiting_for=kind)

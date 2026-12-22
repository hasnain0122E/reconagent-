"""Dispute email drafts: edit, approve and send (R-24 to R-27, G-07, G-12)."""

import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.guardrails.email_rules import email_problems
from app.models import EmailDraftRow, Invoice, Vendor
from app.models.enums import ActorType, EmailStatus
from app.services import audit, mailer
from app.services.matching_service import Actor
from app.services.settings import get_rule_settings


class EmailRefused(Exception):
    """The email may not be edited or sent. The message is shown to the user."""


async def sent_count(session: AsyncSession, invoice_id: uuid.UUID) -> int:
    query = select(func.count()).where(
        EmailDraftRow.invoice_id == invoice_id, EmailDraftRow.status == EmailStatus.SENT
    )
    return await session.scalar(query) or 0


async def vendor_email(session: AsyncSession, invoice: Invoice) -> str | None:
    if invoice.vendor_id is None:
        return None
    return await session.scalar(select(Vendor.email).where(Vendor.id == invoice.vendor_id))


async def _locked(session: AsyncSession, draft_id: uuid.UUID) -> EmailDraftRow:
    query = select(EmailDraftRow).where(EmailDraftRow.id == draft_id).with_for_update()
    return (await session.scalars(query.execution_options(populate_existing=True))).one()


async def edit_draft(
    session: AsyncSession, draft_id: uuid.UUID, subject: str, body: str, user_id: uuid.UUID
) -> EmailDraftRow:
    """A person rewrites the draft. The same rules apply as to the AI's text (G-07)."""
    draft = await _locked(session, draft_id)
    if draft.status not in (EmailStatus.DRAFT, EmailStatus.BLOCKED):
        raise EmailRefused(f"A {draft.status} email cannot be edited")
    invoice = await session.get_one(Invoice, draft.invoice_id)
    problems = email_problems(subject, body, draft.to_email, await vendor_email(session, invoice))
    if problems:
        raise EmailRefused("; ".join(problems))
    before = {"subject": draft.subject, "body": draft.body, "status": draft.status}
    draft.subject, draft.body, draft.status = subject, body, EmailStatus.DRAFT
    after = {"subject": subject, "body": body, "status": draft.status}
    await audit.log(
        session, ActorType.USER, user_id, "email", draft.id, "email.edited", before, after
    )
    return draft


async def approve_draft(session: AsyncSession, draft_id: uuid.UUID, actor: Actor) -> EmailDraftRow:
    """R-25: the approval row the send step checks for. Approving again changes nothing."""
    draft = await _locked(session, draft_id)
    if draft.status in (EmailStatus.APPROVED, EmailStatus.SENT):
        return draft
    if draft.status != EmailStatus.DRAFT:
        raise EmailRefused(f"A {draft.status} email cannot be approved")
    draft.status = EmailStatus.APPROVED
    draft.approved_by = actor.id
    draft.idempotency_key = f"dispute-email:{draft.id}"  # G-12
    await audit.log(
        session,
        actor.type,
        actor.id,
        "email",
        draft.id,
        "email.approved",
        after={"to": draft.to_email},
    )
    return draft


async def discard_draft(session: AsyncSession, draft_id: uuid.UUID, actor: Actor) -> None:
    draft = await _locked(session, draft_id)
    if draft.status == EmailStatus.SENT:
        raise EmailRefused("A sent email cannot be discarded")
    before = {"status": draft.status}
    draft.status = EmailStatus.DISCARDED
    await audit.log(
        session,
        actor.type,
        actor.id,
        "email",
        draft.id,
        "email.discarded",
        before,
        {"status": draft.status},
    )


async def send_dispute_email(session: AsyncSession, draft_id: uuid.UUID, actor: Actor) -> bool:
    """Send an approved draft once. False = it was already sent (a retried step, G-12).

    The row stays locked while the mail goes out, so a second attempt waits and then sees SENT.
    """
    draft = await _locked(session, draft_id)
    if draft.status == EmailStatus.SENT:
        return False
    if draft.status != EmailStatus.APPROVED or draft.approved_by is None:
        raise EmailRefused("This email has not been approved")  # R-25
    invoice = await session.get_one(Invoice, draft.invoice_id)
    on_file = await vendor_email(session, invoice)
    if not on_file or on_file.lower() != draft.to_email.lower():  # R-26
        raise EmailRefused("The recipient is not the vendor's email on file")
    limit = (await get_rule_settings(session)).max_dispute_emails
    if await sent_count(session, invoice.id) >= limit:  # R-27
        raise EmailRefused(f"{limit} dispute emails were already sent; a manager has to take over")
    await mailer.send(
        draft.to_email, draft.subject, draft.body, draft.idempotency_key or str(draft.id)
    )
    draft.status = EmailStatus.SENT
    draft.sent_at = datetime.now(UTC)
    await audit.log(
        session, actor.type, actor.id, "email", draft.id, "email.sent", after={"to": draft.to_email}
    )
    return True

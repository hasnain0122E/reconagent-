"""What the routes need from the graph: what it waits for, and how to hand it a decision."""

import uuid
from typing import Any

from fastapi import BackgroundTasks
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.decisions import ACTIONS, MIN_REASON_LENGTH, STAFF, check_decision
from app.graphs import runtime
from app.models import Invoice, InvoiceLine, User
from app.models.enums import ActorType, InvoiceStatus
from app.schemas.workflow import EDITABLE_FIELDS, ActionOption, FieldsIn
from app.services import audit
from app.services.decisions import (
    DecisionRefused,
    HumanDecision,
    approval_verdict,
    check_human_decision,
    latest_reason_codes,
)
from app.services.emails import sent_count
from app.services.settings import get_rule_settings

# A finished run whose data a person changes is checked again from the start of the checks.
RESTARTABLE = (
    InvoiceStatus.NEEDS_MANUAL,
    InvoiceStatus.UNKNOWN_VENDOR,
    InvoiceStatus.ON_HOLD,
    InvoiceStatus.DISPUTED,
    InvoiceStatus.EXCEPTION,  # ended on a duplicate
)


class Conflict(Exception):
    """409: the invoice is not in a state for this."""


async def waiting_for(invoice_id: uuid.UUID) -> dict[str, Any] | None:
    if await runtime.is_running(invoice_id):
        raise Conflict("The invoice is being processed; try again in a moment")
    return await runtime.pending_action(invoice_id)


async def decide(
    session: AsyncSession,
    invoice: Invoice,
    user: User,
    action: str,
    background: BackgroundTasks,
    reason: str | None = None,
    comment: str | None = None,
) -> str:
    """Check the decision now (409 or 403), then resume the graph in the background."""
    pending = await waiting_for(invoice.id)
    kind = pending["type"] if pending else None
    if kind is None or action not in ACTIONS.get(kind, {}):
        raise Conflict(f"This invoice is not waiting for '{action}'")
    value = {"action": action, "user_id": str(user.id), "reason": reason, "comment": comment}
    await check_human_decision(session, invoice, kind, HumanDecision.from_value(value))
    runtime.schedule(background, runtime.resume_invoice, invoice.id, value)
    return kind


async def edit_fields(
    session: AsyncSession,
    invoice: Invoice,
    fields: FieldsIn,
    user: User,
    background: BackgroundTasks,
) -> None:
    """Save a person's corrections and run the checks again (R-22 fix, G-08, SD-1)."""
    pending = await waiting_for(invoice.id)
    resume = bool(pending and pending["type"] == "exception_decision")
    if not resume and (pending or invoice.status not in RESTARTABLE):
        raise Conflict(f"An invoice in status {invoice.status} cannot be edited now")

    changes = {
        name: getattr(fields, name) for name in EDITABLE_FIELDS if name in fields.model_fields_set
    }
    before = {name: getattr(invoice, name) for name in changes}
    for name, value in changes.items():
        setattr(invoice, name, value)
    confirmed = {*changes, *fields.confirmed_fields}
    if fields.lines is not None:
        before["lines"] = len(invoice.lines)
        invoice.lines.clear()
        await session.flush()
        for number, line in enumerate(fields.lines, start=1):
            invoice.lines.append(InvoiceLine(line_no=number, **line.model_dump()))
        confirmed.add("lines")
    # A person checked these values, so they are no longer low-confidence (R-06).
    invoice.field_confidence = (invoice.field_confidence or {}) | dict.fromkeys(confirmed, 1.0)
    invoice.last_edited_by = user.id
    try:
        await session.flush()
    except IntegrityError as exc:
        await session.rollback()
        raise Conflict("Another invoice of this vendor already has this invoice number") from exc
    after = changes | ({"lines": len(fields.lines)} if fields.lines is not None else {})
    await audit.log(
        session,
        ActorType.USER,
        user.id,
        "invoice",
        invoice.id,
        "invoice.fields_edited",
        before,
        after | {"confirmed": sorted(confirmed)},
    )
    await session.commit()
    value = {"action": "fix", "user_id": str(user.id)}
    if resume:
        runtime.schedule(background, runtime.resume_invoice, invoice.id, value)
    else:
        uploader = invoice.uploaded_by or user.id
        runtime.schedule(background, runtime.restart_invoice, invoice.id, value, uploader)


__all__ = ["Conflict", "DecisionRefused", "decide", "edit_fields", "waiting_for"]


async def action_options(
    session: AsyncSession, invoice: Invoice, user: User, pending: dict[str, Any] | None
) -> list[ActionOption]:
    """What this user could do now, with the same checks the decision route runs (G-11).

    The written reason for `accept` is asked for in the dialog, so it is not checked here.
    """
    options = [_edit_option(invoice, user, pending)]
    if pending is None:
        return options
    waiting = pending["type"]
    settings = await get_rule_settings(session)
    reason_codes = await latest_reason_codes(session, invoice.id)
    emails = await sent_count(session, invoice.id)
    for action in ACTIONS.get(waiting, {}):
        problem = check_decision(
            waiting,
            action,
            user.role,
            reason_codes,
            "x" * MIN_REASON_LENGTH,
            emails,
            settings.max_dispute_emails,
        )
        if problem is None and waiting == "payment_approval" and action == "approve":
            verdict = await approval_verdict(session, invoice, user)
            problem = None if verdict.allowed else verdict.reason
        options.append(ActionOption(action=action, allowed=problem is None, reason=problem))
    return options


def _edit_option(invoice: Invoice, user: User, pending: dict[str, Any] | None) -> ActionOption:
    if user.role not in STAFF:
        return ActionOption(action="edit_fields", allowed=False, reason="Your role cannot do this")
    waiting = pending["type"] if pending else None
    if waiting == "exception_decision" or (waiting is None and invoice.status in RESTARTABLE):
        return ActionOption(action="edit_fields", allowed=True)
    reason = f"An invoice in status {invoice.status} cannot be edited now"
    return ActionOption(action="edit_fields", allowed=False, reason=reason)

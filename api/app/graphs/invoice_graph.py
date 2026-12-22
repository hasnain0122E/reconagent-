"""The invoice state machine (spec 05). Code decides every status; AI only reads and writes text.

Every node runs inside `_node`, which opens a database session, counts steps (G-14), publishes
progress for the live view, commits before a pause, and hands the invoice to a person when
anything fails (G-05). Pauses are interrupt() calls: a person's API call resumes them (G-11).
"""

import asyncio
import logging
import smtplib
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.errors import GraphBubbleUp
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Command, interrupt
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import undefer

from app.agents.communication import draft_email
from app.agents.exception_analyst import ExceptionAnalysis, analyze_exception
from app.agents.extraction import MAX_IMAGES, extract_once, sum_problems, transcribe_pages
from app.agents.llm import AIUnavailable, TokenBudget
from app.db import session_scope
from app.domain.decisions import STAFF
from app.domain.facts import exception_facts
from app.graphs import events
from app.graphs.state import InvoiceState
from app.guardrails.grounding import cited_numbers
from app.guardrails.injection import detect
from app.guardrails.pii import mask_bank_numbers
from app.models import Approval, EmailDraftRow, Invoice, InvoiceException, InvoiceFile, InvoiceLine
from app.models import User as UserRow
from app.models.enums import ActorType, EmailStatus, InvoiceStatus, Role
from app.schemas.invoice import InvoiceExtract
from app.schemas.matching import MatchResult, ReasonCode
from app.services import audit, decisions, emails, mailer
from app.services.decisions import DecisionRefused, HumanDecision
from app.services.documents import DocumentContent, UnreadableDocument, read_document
from app.services.emails import EmailRefused
from app.services.intake import needs_manual
from app.services.matching_service import SYSTEM, Actor, InvalidTransition, run_checks
from app.services.matching_service import transition_status as set_status
from app.services.settings import get_rule_settings
from app.tools.context import LoopDetected, ToolContext
from app.tools.email_tools import get_email_template

logger = logging.getLogger(__name__)
MAX_STEPS = 15  # G-14, counted since the last human action
MAX_EXTRACT_ATTEMPTS = 2  # R-05
EXTRACTION_AGENT = Actor(ActorType.AGENT, "extraction")
COMMUNICATION_AGENT = Actor(ActorType.AGENT, "communication")
SEND_FAILURES = (mailer.MailNotConfigured, smtplib.SMTPException, OSError)


class Stop(Exception):
    """End the run and give the invoice to a person."""

    def __init__(self, reason: str, message: str) -> None:
        super().__init__(message)
        self.reason = reason


@dataclass
class Step:
    """What a node gets: its session, the graph state and the run's token budget."""

    session: AsyncSession
    state: InvoiceState
    invoice_id: uuid.UUID
    budget: TokenBudget

    async def invoice(self) -> Invoice:
        return await self.session.get_one(Invoice, self.invoice_id, populate_existing=True)

    @property
    def decision(self) -> HumanDecision:
        return HumanDecision.from_value(self.state["human_decision"] or {})


NodeFn = Callable[[Step], Awaitable[Command]]


async def fail_safe(invoice_id: uuid.UUID, reason: str, message: str) -> None:
    """Hand the invoice to a person (G-05). Where that is not allowed, it keeps its status."""
    async with session_scope() as session:
        invoice = await session.get_one(Invoice, invoice_id, populate_existing=True)
        try:
            await needs_manual(session, invoice, reason, message)
        except InvalidTransition:
            await audit.log(
                session,
                ActorType.SYSTEM,
                None,
                "invoice",
                invoice_id,
                "invoice.stopped",
                after={"reason": reason, "status": invoice.status},
            )
        await session.commit()
    events.publish(invoice_id, "stopped", "failed", message)


def _node(name: str) -> Callable[[NodeFn], Callable[[InvoiceState], Awaitable[Command]]]:
    def wrap(fn: NodeFn) -> Callable[[InvoiceState], Awaitable[Command]]:
        async def run(state: InvoiceState) -> Command:
            invoice_id = uuid.UUID(state["invoice_id"])
            steps = state.get("step_count", 0) + 1
            budget = TokenBudget(
                used=state.get("tokens_used", 0), cost=Decimal(state.get("cost_usd", "0"))
            )
            events.publish(invoice_id, name, "running")
            try:
                async with session_scope() as session:
                    try:
                        if steps > MAX_STEPS:
                            raise Stop("STEP_LIMIT", "Too many automatic steps")
                        command = await fn(Step(session, state, invoice_id, budget))
                        await session.commit()
                    except GraphBubbleUp:  # a pause: keep what was done before it
                        await session.commit()
                        events.publish(invoice_id, name, "waiting")
                        raise
                    except BaseException:
                        await session.rollback()
                        raise
            except (Stop, AIUnavailable) as exc:
                await fail_safe(invoice_id, exc.reason, str(exc))
                return Command(goto=END, update={"errors": [str(exc)]})
            except GraphBubbleUp:
                raise
            except Exception:
                logger.exception("Step %s failed for invoice %s", name, invoice_id)
                await fail_safe(invoice_id, "PROCESSING_FAILED", "Automatic processing failed")
                return Command(goto=END, update={"errors": ["Automatic processing failed"]})
            usage = {
                "step_count": steps,
                "tokens_used": budget.used,
                "cost_usd": str(budget.cost),
            }
            update = usage | (command.update or {})
            if command.goto == END:
                events.publish(invoice_id, name, "done")
            return Command(goto=command.goto, update=update)

        # Not functools.wraps: LangGraph reads the input type from the signature it exposes.
        run.__name__, run.__doc__ = fn.__name__, fn.__doc__
        return run

    return wrap


def _refuse_injection(text: str) -> None:
    if passage := detect(text):
        raise Stop("PROMPT_INJECTION_SUSPECTED", f"Suspicious text in the document: {passage}")


async def _load_document(session: AsyncSession, invoice_id: uuid.UUID) -> DocumentContent:
    query = select(InvoiceFile).where(InvoiceFile.invoice_id == invoice_id)
    file = (await session.scalars(query.options(undefer(InvoiceFile.data)))).one()
    try:
        content = await asyncio.to_thread(read_document, file.data, file.content_type)
    except UnreadableDocument as exc:
        raise Stop("UNREADABLE_FILE", str(exc)) from exc
    if len(content.images) > MAX_IMAGES:
        raise Stop(
            "TOO_MANY_SCANNED_PAGES", f"Only {MAX_IMAGES} scanned pages can be read automatically"
        )
    return content


@_node("ingest")
async def ingest(step: Step) -> Command:
    """Documents and input guardrails: no model sees a document that fails them (G-02)."""
    content = await _load_document(step.session, step.invoice_id)
    _refuse_injection(content.text)  # before any model call
    text, confidence = content.text, 1.0
    if content.images:
        transcript = await transcribe_pages(
            step.session, content.images, step.invoice_id, step.budget
        )
        if transcript is None:
            raise Stop("EXTRACTION_FAILED", "The scanned pages could not be read reliably")
        text, confidence = f"{text}\n\n{transcript.text}".strip(), transcript.confidence
        _refuse_injection(text)  # the text of a scan is only known now
    update = {
        "text": mask_bank_numbers(text),  # G-03: never stored or sent unmasked
        "scan_confidence": confidence,
        "extract_attempts": 0,
        "problem": "",
    }
    return Command(goto="extract", update=update)


@_node("extract")
async def extract(step: Step) -> Command:
    answer = await extract_once(
        step.session,
        step.state["text"],
        step.invoice_id,
        step.budget,
        step.state.get("problem", ""),
    )
    data = answer.value.model_dump(mode="json") if answer.value else None
    update = {
        "extract": data,
        "problem": answer.error,
        "extract_attempts": step.state.get("extract_attempts", 0) + 1,
    }
    return Command(goto="validate_extract", update=update)


async def save_extract(session: AsyncSession, invoice: Invoice, extract: InvoiceExtract) -> None:
    for name in InvoiceExtract.model_fields:
        if name != "lines":
            setattr(invoice, name, getattr(extract, name))
    for number, line in enumerate(extract.lines, start=1):
        session.add(InvoiceLine(invoice_id=invoice.id, line_no=number, **line.model_dump()))
    await set_status(
        session,
        invoice,
        InvoiceStatus.EXTRACTED,
        EXTRACTION_AGENT,
        action="invoice.extracted",
        details={"lines": len(extract.lines), "total": extract.total},
    )


@_node("validate_extract")
async def validate_extract(step: Step) -> Command:
    """Pydantic, then sums (R-08). Read once more if either fails (R-05)."""
    data = step.state.get("extract")
    extract = InvoiceExtract.model_validate(data) if data else None
    problem = sum_problems(extract) if extract else (step.state.get("problem") or "No data")
    if problem and step.state.get("extract_attempts", 0) < MAX_EXTRACT_ATTEMPTS:
        return Command(goto="extract", update={"problem": problem})
    if extract is None:
        raise Stop("EXTRACTION_FAILED", "The document could not be read reliably")
    # Wrong sums after two readings may be the invoice's own mistake; the checks flag them.
    limit = step.state.get("scan_confidence", 1.0)  # R-06: not surer than the scan reading
    extract.field_confidence = {k: min(v, limit) for k, v in extract.field_confidence.items()}
    await save_extract(step.session, await step.invoice(), extract)
    return Command(goto="run_checks", update={"extract": None, "problem": ""})


@_node("run_checks")
async def check(step: Step) -> Command:
    result = await run_checks(step.session, step.invoice_id)
    invoice = await step.invoice()
    update = {
        "match_result": result.model_dump(mode="json"),
        "reason_codes": [code.value for code in result.reason_codes],  # plain text in checkpoints
        "vendor_id": str(invoice.vendor_id) if invoice.vendor_id else None,
        "analysis": None,
    }
    if invoice.status == InvoiceStatus.MATCHED:
        return Command(goto="await_payment_approval", update=update)
    # Blocking problems: a person deals with them on the invoice page; nothing to explain.
    blocking = invoice.status in (InvoiceStatus.UNKNOWN_VENDOR, InvoiceStatus.ON_HOLD)
    if blocking or ReasonCode.DUPLICATE in result.reason_codes:
        return Command(goto=END, update=update)
    return Command(goto="analyze_exception", update=update)


async def _facts(step: Step, invoice: Invoice) -> list[dict[str, Any]]:
    settings = await get_rule_settings(step.session)
    result = MatchResult.model_validate(step.state["match_result"])
    return exception_facts(
        result, invoice.total, invoice.invoice_number, invoice.po_number, settings
    )


async def _tool_context(step: Step, agent: str) -> ToolContext:
    """The agent's tools run with the uploader's role (G-10)."""
    user = await step.session.get(UserRow, uuid.UUID(step.state["user_id"]))
    role = user.role if user and user.is_active else Role.CLERK
    return ToolContext(step.session, user.id if user else uuid.UUID(int=0), role, agent)


def _sources(facts: list[dict[str, Any]], context: ToolContext) -> dict[str, Any]:
    sources: dict[str, Any] = {"facts": facts}
    for seen in context.results:
        sources.setdefault(seen["tool"], []).append(seen["result"])
    return sources


@_node("analyze_exception")
async def analyze(step: Step) -> Command:
    invoice = await step.invoice()
    facts = await _facts(step, invoice)
    context = await _tool_context(step, "exception_analyst")
    vendor_id = uuid.UUID(step.state["vendor_id"]) if step.state.get("vendor_id") else None
    try:
        analysis, _ = await analyze_exception(
            step.session, context, invoice.id, vendor_id, facts, step.budget
        )
    except LoopDetected as exc:  # G-17: stop the agent; a person still gets the exception
        await audit.log(
            step.session,
            ActorType.AGENT,
            "exception_analyst",
            "invoice",
            invoice.id,
            "agent.loop_stopped",
            after={"why": str(exc)},
        )
        analysis = None
    explained = {item.reason_code: item for item in (analysis or ExceptionAnalysis(items=[])).items}
    sources = _sources(facts, context)
    for code in step.state.get("reason_codes", []):
        item = explained.get(code)
        step.session.add(
            InvoiceException(
                invoice_id=invoice.id,
                reason_code=code,
                ai_summary=item.explanation if item else None,  # None = explanation unavailable
                suggested_action=item.suggested_action if item else None,
                cited_numbers=cited_numbers(item.explanation, sources) if item else None,
            )
        )
    update = {"analysis": analysis.model_dump(mode="json") if analysis else None}
    return Command(goto="await_exception_decision", update=update)


def _resumed(step: Step, value: dict[str, Any]) -> dict[str, Any]:
    """A person acted: the step count and token budget start again (G-14, G-15)."""
    return {"human_decision": value, "step_count": 0, "tokens_used": 0}


async def _refused(step: Step, decision: HumanDecision, why: str, again: str) -> Command:
    await decisions.log_refusal(step.session, step.invoice_id, decision, why)
    return Command(goto=again, update={"errors": [why], "step_count": 0})


@_node("await_exception_decision")
async def await_exception_decision(step: Step) -> Command:
    errors = step.state.get("errors") or []
    value = interrupt(
        {
            "type": "exception_decision",
            "reason_codes": step.state.get("reason_codes", []),
            "actions": ["fix", "accept", "dispute", "reject"],
            "message": errors[-1] if errors else "",
        }
    )
    step.state = {**step.state, "human_decision": value}
    decision, invoice = step.decision, await step.invoice()
    update = _resumed(step, value)
    if decision.action == "fix":  # the fields were saved by the API call that resumed this
        user = await step.session.get(UserRow, decision.user_id)
        if user is None or user.role not in STAFF:
            return await _refused(
                step, decision, "Your role cannot do this", "await_exception_decision"
            )
        return Command(goto="reopen", update=update)
    try:
        await decisions.check_human_decision(step.session, invoice, "exception_decision", decision)
    except DecisionRefused as exc:
        return await _refused(step, decision, str(exc), "await_exception_decision")
    if decision.action == "accept":
        await decisions.accept_exception(step.session, invoice, decision)
        return Command(goto="await_payment_approval", update=update)
    if decision.action == "dispute":
        return Command(goto="draft_email", update=update)
    await decisions.reject_invoice(step.session, invoice, decision)
    return Command(goto=END, update=update)


@_node("reopen")
async def reopen(step: Step) -> Command:
    """A person changed the data: everything is checked again (R-22 fix)."""
    decision, invoice = step.decision, await step.invoice()
    await decisions.resolve_open_exceptions(step.session, invoice.id, "fixed", decision.user_id)
    await set_status(
        step.session, invoice, InvoiceStatus.EXTRACTED, decision.actor, action="invoice.reopened"
    )
    return Command(goto="run_checks", update={"restart": False})


@_node("draft_email")
async def write_email(step: Step) -> Command:
    invoice = await step.invoice()
    to_email = await emails.vendor_email(step.session, invoice)
    if not to_email:
        update = {"errors": ["The vendor has no email address on file"]}
        return Command(goto="await_exception_decision", update=update)
    facts = await _facts(step, invoice)
    context = await _tool_context(step, "communication")
    template = await get_email_template(context, step.state.get("reason_codes", []))
    vendor_name = invoice.vendor_name or ""
    if invoice.vendor_id:
        from app.models import Vendor

        vendor_name = (await step.session.get_one(Vendor, invoice.vendor_id)).name
    draft, problems = await draft_email(
        step.session, invoice.id, vendor_name, to_email, template, facts, step.budget
    )
    if draft is None:
        return Command(goto="await_exception_decision", update={"errors": problems})
    row = EmailDraftRow(
        invoice_id=invoice.id,
        to_email=to_email,  # R-26: from the vendor record, never from the AI
        subject=draft.subject,
        body=draft.body,
        status=EmailStatus.BLOCKED if problems else EmailStatus.DRAFT,
    )
    step.session.add(row)
    await step.session.flush()
    await audit.log(
        step.session,
        ActorType.AGENT,
        "communication",
        "email",
        row.id,
        "email.drafted",
        after={"status": row.status, "problems": problems},
    )
    update = {"email_draft_id": str(row.id), "errors": problems}
    return Command(goto="await_email_approval", update=update)


@_node("await_email_approval")
async def await_email_approval(step: Step) -> Command:
    errors = step.state.get("errors") or []
    value = interrupt(
        {
            "type": "email_approval",
            "draft_id": step.state.get("email_draft_id"),
            "actions": ["send", "discard"],
            "message": errors[-1] if errors else "",
        }
    )
    step.state = {**step.state, "human_decision": value}
    decision, invoice = step.decision, await step.invoice()
    draft_id = uuid.UUID(step.state["email_draft_id"])
    update = _resumed(step, value)
    try:
        await decisions.check_human_decision(step.session, invoice, "email_approval", decision)
        if decision.action == "send":
            await emails.approve_draft(step.session, draft_id, decision.actor)
            return Command(goto="send_email", update=update)
        await emails.discard_draft(step.session, draft_id, decision.actor)
    except (DecisionRefused, EmailRefused) as exc:
        return await _refused(step, decision, str(exc), "await_email_approval")
    return Command(goto="await_exception_decision", update=update | {"email_draft_id": None})


@_node("send_email")
async def send_email(step: Step) -> Command:
    """R-25 to R-27, G-12: only an approved draft, only once, at most 3 per invoice."""
    decision, invoice = step.decision, await step.invoice()
    draft_id = uuid.UUID(step.state["email_draft_id"])
    try:
        await emails.send_dispute_email(step.session, draft_id, decision.actor)
    except EmailRefused as exc:
        return Command(goto="await_exception_decision", update={"errors": [str(exc)]})
    except SEND_FAILURES:
        logger.exception("Sending dispute email %s failed", draft_id)
        message = "The email could not be sent. Try again later."
        return Command(goto="await_email_approval", update={"errors": [message]})
    await set_status(
        step.session, invoice, InvoiceStatus.DISPUTED, decision.actor, action="invoice.disputed"
    )
    return Command(goto=END)


@_node("await_payment_approval")
async def await_payment_approval(step: Step) -> Command:
    invoice = await step.invoice()
    if invoice.status == InvoiceStatus.MATCHED:
        await set_status(
            step.session,
            invoice,
            InvoiceStatus.PENDING_APPROVAL,
            SYSTEM,
            action="invoice.approval_requested",
        )
    approvals = await step.session.scalar(
        select(func.count()).where(Approval.invoice_id == invoice.id)
    )
    errors = step.state.get("errors") or []
    value = interrupt(
        {
            "type": "payment_approval",
            "total": str(invoice.total),
            "approvals": approvals,
            "actions": ["approve", "reject"],
            "message": errors[-1] if errors else "",
        }
    )
    step.state = {**step.state, "human_decision": value}
    decision, invoice = step.decision, await step.invoice()
    update = _resumed(step, value) | {"errors": []}
    try:
        await decisions.check_human_decision(step.session, invoice, "payment_approval", decision)
        if decision.action == "reject":
            await decisions.reject_payment(step.session, invoice, decision)
            return Command(goto=END, update=update)
        if not await decisions.record_approval(step.session, invoice, decision):
            return Command(goto="await_payment_approval", update=update)  # SD-2: one more
    except DecisionRefused as exc:
        return await _refused(step, decision, str(exc), "await_payment_approval")
    return Command(goto=END, update=update)


NODES: dict[str, tuple[Callable[..., Any], tuple[str, ...]]] = {
    "ingest": (ingest, ("extract",)),
    "extract": (extract, ("validate_extract",)),
    "validate_extract": (validate_extract, ("extract", "run_checks")),
    "run_checks": (check, ("await_payment_approval", "analyze_exception", END)),
    "analyze_exception": (analyze, ("await_exception_decision",)),
    "await_exception_decision": (
        await_exception_decision,
        ("await_exception_decision", "reopen", "await_payment_approval", "draft_email", END),
    ),
    "reopen": (reopen, ("run_checks",)),
    "draft_email": (write_email, ("await_email_approval", "await_exception_decision")),
    "await_email_approval": (
        await_email_approval,
        ("await_email_approval", "send_email", "await_exception_decision"),
    ),
    "send_email": (send_email, ("await_exception_decision", "await_email_approval", END)),
    "await_payment_approval": (await_payment_approval, ("await_payment_approval", END)),
}


def build_graph(checkpointer: BaseCheckpointSaver) -> CompiledStateGraph:
    graph = StateGraph(InvoiceState)
    for name, (fn, destinations) in NODES.items():
        graph.add_node(name, fn, destinations=destinations)
    graph.add_conditional_edges(
        START, lambda state: "reopen" if state.get("restart") else "ingest", ["ingest", "reopen"]
    )
    return graph.compile(checkpointer=checkpointer)

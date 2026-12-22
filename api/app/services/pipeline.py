"""Temporary processing in one function. Spec 05 replaces it with the LangGraph graph."""

import asyncio
import logging
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import undefer

from app.agents.extraction import AGENT, MAX_IMAGES, extract_invoice, transcribe_pages
from app.agents.llm import AIUnavailable, TokenBudget
from app.db import session_scope
from app.guardrails.injection import detect
from app.models import Invoice, InvoiceFile, InvoiceLine
from app.models.enums import ActorType, InvoiceStatus
from app.schemas.invoice import InvoiceExtract
from app.services.documents import DocumentContent, UnreadableDocument, read_document
from app.services.intake import needs_manual
from app.services.matching_service import Actor, run_checks, transition_status

logger = logging.getLogger(__name__)
EXTRACTION_AGENT = Actor(ActorType.AGENT, AGENT)


class Stop(Exception):
    """End processing and give the invoice to a person."""

    def __init__(self, reason: str, message: str) -> None:
        super().__init__(message)
        self.reason = reason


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


def _refuse_injection(text: str) -> None:
    if passage := detect(text):
        raise Stop("PROMPT_INJECTION_SUSPECTED", f"Suspicious text in the document: {passage}")


async def _read_scans(
    session: AsyncSession, content: DocumentContent, invoice_id: uuid.UUID, budget: TokenBudget
) -> tuple[str, float]:
    """All text of the document, and how sure the reading of its scanned pages is."""
    if not content.images:
        return content.text, 1.0
    transcript = await transcribe_pages(session, content.images, invoice_id, budget)
    if transcript is None:
        raise Stop("EXTRACTION_FAILED", "The scanned pages could not be read reliably")
    return f"{content.text}\n\n{transcript.text}".strip(), transcript.confidence


def _limit_confidence(extract: InvoiceExtract, limit: float) -> None:
    """A value cannot be more certain than the reading of the page it came from (R-06)."""
    scores = extract.field_confidence
    extract.field_confidence = {name: min(score, limit) for name, score in scores.items()}


async def save_extract(session: AsyncSession, invoice: Invoice, extract: InvoiceExtract) -> None:
    for name in InvoiceExtract.model_fields:
        if name != "lines":
            setattr(invoice, name, getattr(extract, name))
    for number, line in enumerate(extract.lines, start=1):
        session.add(InvoiceLine(invoice_id=invoice.id, line_no=number, **line.model_dump()))
    await transition_status(
        session,
        invoice,
        InvoiceStatus.EXTRACTED,
        EXTRACTION_AGENT,
        action="invoice.extracted",
        details={"lines": len(extract.lines), "total": extract.total},
    )


async def _process(session: AsyncSession, invoice: Invoice) -> None:
    content = await _load_document(session, invoice.id)
    _refuse_injection(content.text)
    budget = TokenBudget()
    text, confidence = await _read_scans(session, content, invoice.id, budget)
    _refuse_injection(text)
    extract = await extract_invoice(session, text, invoice.id, budget)
    if extract is None:
        raise Stop("EXTRACTION_FAILED", "The document could not be read reliably")
    _limit_confidence(extract, confidence)
    await save_extract(session, invoice, extract)
    await run_checks(session, invoice.id)
    await session.commit()


async def process_invoice(invoice_id: uuid.UUID) -> None:
    """Runs in the background after the upload. Any failure ends in NEEDS_MANUAL (G-05)."""
    async with session_scope() as session:
        invoice = await session.get_one(Invoice, invoice_id)
        if invoice.status != InvoiceStatus.RECEIVED:
            return
        try:
            await _process(session, invoice)
            return
        except (Stop, AIUnavailable) as exc:
            reason, message = exc.reason, str(exc)
        except Exception:
            logger.exception("Processing invoice %s failed", invoice_id)
            reason, message = "PROCESSING_FAILED", "Automatic processing failed"
        await session.rollback()
        invoice = await session.get_one(Invoice, invoice_id)  # the rollback expired it
        await needs_manual(session, invoice, reason, message)
        await session.commit()

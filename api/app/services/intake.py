"""R-01 to R-04: check an uploaded file and store it with a new invoice."""

import asyncio
import hashlib
import re
import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Invoice, InvoiceFile
from app.models.enums import ActorType, InvoiceSource, InvoiceStatus
from app.services import audit
from app.services.documents import UnreadableDocument, count_pages
from app.services.matching_service import SYSTEM, Actor, transition_status

MAX_BYTES = 10 * 1024 * 1024
MAX_PAGES = 20
# The first bytes decide the type; the file name and browser type can say anything.
SIGNATURES = {
    b"%PDF-": "application/pdf",
    b"\x89PNG\r\n\x1a\n": "image/png",
    b"\xff\xd8\xff": "image/jpeg",
}


class RejectedFile(Exception):
    """R-01: the file is not accepted. The message is shown to the user."""


class DuplicateFile(Exception):
    """R-02: exactly this file was uploaded before."""

    def __init__(self, invoice_id: uuid.UUID, filename: str) -> None:
        super().__init__(f"{filename} was already uploaded")
        self.invoice_id = invoice_id


@dataclass(frozen=True)
class CheckedFile:
    filename: str
    content_type: str
    data: bytes
    sha256: str
    page_count: int | None  # None = the file cannot be opened (R-04)


def _safe_name(filename: str | None) -> str:
    name = re.split(r"[\\/]", filename or "")[-1]
    return re.sub(r"[\x00-\x1f\x7f\"]", "", name).strip()[:200] or "invoice"


async def check_file(filename: str | None, data: bytes) -> CheckedFile:
    name = _safe_name(filename)
    if not data:
        raise RejectedFile(f"{name} is empty")
    if len(data) > MAX_BYTES:
        raise RejectedFile(f"{name} is larger than 10 MB")
    content_type = next((kind for sig, kind in SIGNATURES.items() if data.startswith(sig)), None)
    if content_type is None:
        raise RejectedFile(f"{name} is not a PDF, PNG or JPG file")
    try:
        pages = await asyncio.to_thread(count_pages, data, content_type)
    except UnreadableDocument:
        pages = None
    if pages is not None and pages > MAX_PAGES:
        raise RejectedFile(f"{name} has {pages} pages; the limit is {MAX_PAGES}")
    return CheckedFile(name, content_type, data, hashlib.sha256(data).hexdigest(), pages)


async def _find_duplicate(session: AsyncSession, sha256: str) -> uuid.UUID | None:
    return await session.scalar(select(InvoiceFile.invoice_id).where(InvoiceFile.sha256 == sha256))


async def store_file(session: AsyncSession, file: CheckedFile, user_id: uuid.UUID) -> Invoice:
    """Create the RECEIVED invoice with its file and audit row (R-03)."""
    if existing := await _find_duplicate(session, file.sha256):
        raise DuplicateFile(existing, file.filename)
    invoice = Invoice(uploaded_by=user_id, source=InvoiceSource.UPLOAD)
    try:
        async with session.begin_nested():
            session.add(invoice)
            await session.flush()
            session.add(
                InvoiceFile(
                    invoice_id=invoice.id,
                    filename=file.filename,
                    content_type=file.content_type,
                    size_bytes=len(file.data),
                    sha256=file.sha256,
                    data=file.data,
                    page_count=file.page_count,
                )
            )
    except IntegrityError as exc:  # the same file was uploaded at the same moment
        existing = await _find_duplicate(session, file.sha256)
        if existing is None:
            raise
        raise DuplicateFile(existing, file.filename) from exc
    await audit.log(
        session,
        ActorType.USER,
        user_id,
        "invoice",
        invoice.id,
        "invoice.received",
        after={
            "status": InvoiceStatus.RECEIVED,
            "source": InvoiceSource.UPLOAD,
            "filename": file.filename,
        },
    )
    if file.page_count is None:
        await needs_manual(
            session, invoice, "UNREADABLE_FILE", "The file is damaged or password-protected"
        )
    return invoice


async def needs_manual(
    session: AsyncSession, invoice: Invoice, reason: str, message: str, actor: Actor = SYSTEM
) -> None:
    """Hand the invoice to a person and record why."""
    await transition_status(
        session,
        invoice,
        InvoiceStatus.NEEDS_MANUAL,
        actor,
        action="invoice.needs_manual",
        details={"reason": reason, "message": message},
    )

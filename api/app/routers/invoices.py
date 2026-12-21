import uuid
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Response, UploadFile, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import undefer

from app.auth.deps import CurrentUser, SessionDep, require_roles
from app.models import InvoiceFile, User
from app.models.enums import InvoiceStatus, Role
from app.services.intake import MAX_BYTES, DuplicateFile, RejectedFile, check_file, store_file
from app.services.pipeline import process_invoice

router = APIRouter(prefix="/invoices", tags=["invoices"])
Uploader = Annotated[User, Depends(require_roles(Role.CLERK, Role.APPROVER, Role.MANAGER))]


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
            background.add_task(process_invoice, invoice.id)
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

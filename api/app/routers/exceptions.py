from typing import Annotated

from fastapi import APIRouter, Query
from sqlalchemy import select

from app.auth.deps import CurrentUser, SessionDep
from app.models import InvoiceException
from app.schemas.workflow import ExceptionOut

router = APIRouter(prefix="/exceptions", tags=["exceptions"])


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

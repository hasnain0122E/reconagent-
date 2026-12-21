"""Temporary (removed in spec 05): try the checks on hand-written invoice data."""

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.auth.deps import SessionDep, require_roles
from app.models.enums import InvoiceStatus, Role
from app.schemas.invoice import InvoiceExtract
from app.schemas.matching import MatchResult
from app.services.matching_service import evaluate

router = APIRouter(prefix="/debug", tags=["debug"])


class DebugMatchOut(BaseModel):
    status: InvoiceStatus
    result: MatchResult


@router.post("/match", dependencies=[Depends(require_roles(Role.ADMIN))])
async def debug_match(body: InvoiceExtract, session: SessionDep) -> DebugMatchOut:
    """Nothing is saved."""
    evaluation = await evaluate(session, body)
    return DebugMatchOut(status=evaluation.status, result=evaluation.result)

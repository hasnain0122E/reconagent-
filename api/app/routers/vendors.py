import uuid
from datetime import datetime
from decimal import Decimal

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select

from app.auth.deps import CurrentUser, SessionDep
from app.models import Vendor
from app.models.enums import VendorStatus

router = APIRouter(prefix="/vendors", tags=["vendors"])


class VendorOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    tax_id: str | None
    email: str | None
    bank_last4: str | None
    status: VendorStatus
    payment_terms_days: int
    hold_until: datetime | None
    early_discount_pct: Decimal | None
    early_discount_days: int | None


@router.get("")
async def list_vendors(_: CurrentUser, session: SessionDep) -> list[VendorOut]:
    vendors = await session.scalars(select(Vendor).order_by(Vendor.name))
    return [VendorOut.model_validate(vendor) for vendor in vendors]

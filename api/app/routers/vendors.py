import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.auth.deps import CurrentUser, SessionDep, require_roles
from app.models import User, Vendor
from app.models.enums import ActorType, Role, VendorStatus
from app.services import audit

router = APIRouter(prefix="/vendors", tags=["vendors"])
Manager = Annotated[User, Depends(require_roles(Role.MANAGER))]
BANK_HOLD = timedelta(hours=48)  # SD-3
FIELDS = (
    "name",
    "tax_id",
    "email",
    "bank_last4",
    "status",
    "payment_terms_days",
    "hold_until",
    "early_discount_pct",
    "early_discount_days",
)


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


class VendorIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=200)
    tax_id: str | None = Field(default=None, max_length=50)
    email: str | None = Field(default=None, max_length=200, pattern=r"^[^@\s]+@[^@\s]+$")
    # Only the last 4 digits are stored (G-03).
    bank_last4: str | None = Field(default=None, pattern=r"^[0-9]{4}$")
    status: VendorStatus = VendorStatus.ACTIVE
    payment_terms_days: int = Field(default=30, ge=0, le=365)
    early_discount_pct: Decimal | None = Field(default=None, ge=0, le=Decimal("0.5"))
    early_discount_days: int | None = Field(default=None, ge=0, le=365)


class VendorUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=200)
    tax_id: str | None = Field(default=None, max_length=50)
    email: str | None = Field(default=None, max_length=200, pattern=r"^[^@\s]+@[^@\s]+$")
    bank_last4: str | None = Field(default=None, pattern=r"^[0-9]{4}$")
    status: VendorStatus | None = None
    payment_terms_days: int | None = Field(default=None, ge=0, le=365)
    early_discount_pct: Decimal | None = Field(default=None, ge=0, le=Decimal("0.5"))
    early_discount_days: int | None = Field(default=None, ge=0, le=365)


def _snapshot(vendor: Vendor) -> dict[str, object]:
    return {name: getattr(vendor, name) for name in FIELDS}


async def _save(session: SessionDep, vendor: Vendor) -> None:
    try:
        async with session.begin_nested():  # a duplicate must not break the transaction
            session.add(vendor)
    except IntegrityError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, "A vendor with this tax ID exists") from exc


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_vendor(body: VendorIn, manager: Manager, session: SessionDep) -> VendorOut:
    vendor = Vendor(**body.model_dump())
    await _save(session, vendor)
    await audit.log(
        session,
        ActorType.USER,
        manager.id,
        "vendor",
        vendor.id,
        "vendor.created",
        after=_snapshot(vendor),
    )
    await session.commit()
    return VendorOut.model_validate(vendor)


@router.patch("/{vendor_id}")
async def update_vendor(
    vendor_id: uuid.UUID, body: VendorUpdate, manager: Manager, session: SessionDep
) -> VendorOut:
    vendor = await session.get(Vendor, vendor_id)
    if vendor is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Vendor not found")
    changes = body.model_dump(exclude_unset=True)
    for required in ("name", "status", "payment_terms_days"):
        if required in changes and changes[required] is None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"{required} is required")
    before = _snapshot(vendor)
    if "bank_last4" in changes and changes["bank_last4"] != vendor.bank_last4:
        # SD-3: new bank details hold every payment to this vendor for 48 hours.
        vendor.hold_until = datetime.now(UTC) + BANK_HOLD
    for name, value in changes.items():
        setattr(vendor, name, value)
    await _save(session, vendor)
    action = (
        "vendor.bank_changed" if vendor.hold_until != before["hold_until"] else "vendor.updated"
    )
    await audit.log(
        session, ActorType.USER, manager.id, "vendor", vendor.id, action, before, _snapshot(vendor)
    )
    await session.commit()
    return VendorOut.model_validate(vendor)

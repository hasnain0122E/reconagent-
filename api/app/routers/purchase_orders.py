import uuid
from datetime import date
from decimal import Decimal

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.auth.deps import CurrentUser, SessionDep
from app.models import GoodsReceipt, PurchaseOrder
from app.models.enums import POStatus

router = APIRouter(prefix="/purchase-orders", tags=["purchase orders"])


class _Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class POLineOut(_Out):
    id: uuid.UUID
    line_no: int
    sku: str | None
    description: str
    qty_ordered: Decimal
    unit_price: Decimal
    qty_invoiced: Decimal


class GRNLineOut(_Out):
    po_line_id: uuid.UUID
    qty_received: Decimal


class GoodsReceiptOut(_Out):
    grn_number: str
    received_date: date
    lines: list[GRNLineOut]


class POVendorOut(_Out):
    id: uuid.UUID
    name: str


class PurchaseOrderOut(_Out):
    id: uuid.UUID
    po_number: str
    status: POStatus
    order_date: date
    currency: str
    vendor: POVendorOut
    lines: list[POLineOut]
    receipts: list[GoodsReceiptOut]


@router.get("/{po_number}")
async def get_purchase_order(
    po_number: str, _: CurrentUser, session: SessionDep
) -> PurchaseOrderOut:
    stmt = (
        select(PurchaseOrder)
        .where(PurchaseOrder.po_number == po_number)
        .options(
            selectinload(PurchaseOrder.vendor),
            selectinload(PurchaseOrder.lines),
            selectinload(PurchaseOrder.receipts).selectinload(GoodsReceipt.lines),
        )
    )
    po = (await session.execute(stmt)).scalar_one_or_none()
    if po is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"No purchase order {po_number}")
    return PurchaseOrderOut.model_validate(po)

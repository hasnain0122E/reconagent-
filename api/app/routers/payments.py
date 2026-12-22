import csv
import io
from typing import Annotated

from fastapi import APIRouter, Depends, Response
from sqlalchemy import select

from app.auth.deps import SessionDep, require_roles
from app.models import Invoice, User, Vendor
from app.models.enums import ActorType, InvoiceStatus, Role
from app.services import audit

router = APIRouter(prefix="/payments", tags=["payments"])
Manager = Annotated[User, Depends(require_roles(Role.MANAGER))]
COLUMNS = [
    "invoice_id",
    "vendor",
    "vendor_tax_id",
    "bank_last4",
    "invoice_number",
    "invoice_date",
    "due_date",
    "currency",
    "amount",
    "urgent",
]


@router.get("/export", response_class=Response)
async def export_payments(user: Manager, session: SessionDep) -> Response:
    """R-30: invoices approved for payment, as CSV for the bank or ERP."""
    rows = await session.execute(
        select(Invoice, Vendor)
        .join(Vendor, Vendor.id == Invoice.vendor_id)
        .where(Invoice.status == InvoiceStatus.APPROVED_FOR_PAYMENT)
        .order_by(Invoice.due_date.nulls_last(), Invoice.created_at)
    )
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(COLUMNS)
    count = 0
    for invoice, vendor in rows:
        count += 1
        writer.writerow(
            [
                invoice.id,
                vendor.name,
                vendor.tax_id,
                vendor.bank_last4,
                invoice.invoice_number,
                invoice.invoice_date,
                invoice.due_date,
                invoice.currency,
                invoice.total,
                invoice.is_urgent,
            ]
        )
    await audit.log(
        session,
        ActorType.USER,
        user.id,
        "payments",
        "export",
        "payments.exported",
        after={"invoices": count},
    )
    await session.commit()
    headers = {"Content-Disposition": 'attachment; filename="payments.csv"'}
    return Response(buffer.getvalue(), media_type="text/csv", headers=headers)

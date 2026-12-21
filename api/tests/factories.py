"""Create invoices in the database from seeded purchase orders."""

from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models import Invoice, InvoiceLine, PurchaseOrder
from app.models.enums import InvoiceStatus

TODAY = date(2026, 12, 21)
CONFIDENT = dict.fromkeys(("vendor_name", "invoice_number", "invoice_date", "total", "lines"), 0.99)


async def invoice_for_po(
    session: AsyncSession,
    source_po: str = "PO-1002",
    *,
    price_factor: str = "1",
    qty_factor: str = "1",
    **changes,
) -> Invoice:
    """An EXTRACTED invoice that bills the whole PO, so it matches unless something is changed."""
    query = (
        select(PurchaseOrder)
        .where(PurchaseOrder.po_number == source_po)
        .options(selectinload(PurchaseOrder.lines), selectinload(PurchaseOrder.vendor))
    )
    po = (await session.execute(query)).scalar_one()
    lines = []
    for po_line in po.lines:
        qty = po_line.qty_ordered * Decimal(qty_factor)
        price = (po_line.unit_price * Decimal(price_factor)).quantize(Decimal("0.01"))
        lines.append(
            InvoiceLine(
                line_no=po_line.line_no,
                description=po_line.description,
                qty=qty,
                unit_price=price,
                line_total=(qty * price).quantize(Decimal("0.01")),
            )
        )
    subtotal = sum((line.line_total for line in lines), Decimal(0))
    values = {
        "vendor_name": po.vendor.name,
        "vendor_tax_id": po.vendor.tax_id,
        "invoice_number": f"INV-{source_po}",
        "invoice_date": date(2026, 12, 15),
        "due_date": date(2027, 1, 14),
        "po_number": source_po,
        "currency": "USD",
        "subtotal": subtotal,
        "tax": Decimal(0),
        "total": subtotal,
        "status": InvoiceStatus.EXTRACTED,
        "field_confidence": CONFIDENT,
        "lines": lines,
    }
    invoice = Invoice(**(values | changes))
    session.add(invoice)
    await session.flush()
    return invoice

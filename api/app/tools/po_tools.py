"""Read-only tools for the Exception Analyst (G-09). Each checks the role and is audited (G-10)."""

import uuid
from typing import Any

from langchain_core.tools import BaseTool, tool
from pydantic_core import to_jsonable_python
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app.domain.decisions import STAFF
from app.models import GoodsReceipt, Invoice, InvoiceException, PurchaseOrder
from app.tools.context import ToolContext

HISTORY_LIMIT = 10


def _keep(context: ToolContext, tool_name: str, result: Any) -> Any:
    """Remember what the agent saw, so its text can be checked against it (G-06)."""
    result = to_jsonable_python(result)
    context.results.append({"tool": tool_name, "result": result})
    return result


async def get_po(context: ToolContext, po_number: str) -> dict[str, Any]:
    await context.authorize("get_po", {"po_number": po_number}, *STAFF)
    query = (
        select(PurchaseOrder)
        .where(func.upper(PurchaseOrder.po_number) == po_number.strip().upper())
        .options(selectinload(PurchaseOrder.lines), selectinload(PurchaseOrder.vendor))
    )
    po = (await context.session.scalars(query)).one_or_none()
    if po is None:
        return _keep(context, "get_po", {"found": False, "po_number": po_number})
    return _keep(
        context,
        "get_po",
        {
            "found": True,
            "po_number": po.po_number,
            "vendor": po.vendor.name,
            "status": po.status,
            "order_date": po.order_date,
            "currency": po.currency,
            "lines": [
                {
                    "line_no": line.line_no,
                    "sku": line.sku,
                    "description": line.description,
                    "qty_ordered": line.qty_ordered,
                    "unit_price": line.unit_price,
                }
                for line in po.lines
            ],
        },
    )


async def get_grn(context: ToolContext, po_number: str) -> dict[str, Any]:
    await context.authorize("get_grn", {"po_number": po_number}, *STAFF)
    query = (
        select(GoodsReceipt)
        .join(PurchaseOrder)
        .where(func.upper(PurchaseOrder.po_number) == po_number.strip().upper())
        .options(selectinload(GoodsReceipt.lines))
        .order_by(GoodsReceipt.received_date)
    )
    receipts = (await context.session.scalars(query)).all()
    po_lines = {}
    if receipts:
        po_query = select(PurchaseOrder).where(PurchaseOrder.id == receipts[0].po_id)
        po = (
            await context.session.scalars(po_query.options(selectinload(PurchaseOrder.lines)))
        ).one()
        po_lines = {line.id: line.line_no for line in po.lines}
    return _keep(
        context,
        "get_grn",
        {
            "po_number": po_number,
            "receipts": [
                {
                    "grn_number": receipt.grn_number,
                    "received_date": receipt.received_date,
                    "lines": [
                        {
                            "po_line_no": po_lines.get(line.po_line_id),
                            "qty_received": line.qty_received,
                        }
                        for line in receipt.lines
                    ],
                }
                for receipt in receipts
            ],
        },
    )


async def get_vendor_history(context: ToolContext, vendor_id: uuid.UUID | None) -> dict[str, Any]:
    await context.authorize("get_vendor_history", {"vendor_id": vendor_id}, *STAFF)
    if vendor_id is None:
        return _keep(context, "get_vendor_history", {"invoices": [], "exceptions_by_reason": {}})
    invoices = await context.session.execute(
        select(Invoice.invoice_number, Invoice.invoice_date, Invoice.total, Invoice.status)
        .where(Invoice.vendor_id == vendor_id)
        .order_by(Invoice.created_at.desc())
        .limit(HISTORY_LIMIT)
    )
    reasons = await context.session.execute(
        select(InvoiceException.reason_code, func.count())
        .join(Invoice, Invoice.id == InvoiceException.invoice_id)
        .where(Invoice.vendor_id == vendor_id)
        .group_by(InvoiceException.reason_code)
    )
    return _keep(
        context,
        "get_vendor_history",
        {
            "invoices": [dict(row._mapping) for row in invoices],
            "exceptions_by_reason": dict(reasons.tuples().all()),
        },
    )


async def get_similar_invoices(context: ToolContext, invoice_id: uuid.UUID) -> dict[str, Any]:
    """Other invoices of the same vendor with the same total or invoice number."""
    await context.authorize("get_similar_invoices", {"invoice_id": invoice_id}, *STAFF)
    invoice = await context.session.get_one(Invoice, invoice_id)
    if invoice.vendor_id is None:
        return _keep(context, "get_similar_invoices", {"invoices": []})
    rows = await context.session.execute(
        select(Invoice.invoice_number, Invoice.invoice_date, Invoice.total, Invoice.status)
        .where(
            Invoice.vendor_id == invoice.vendor_id,
            Invoice.id != invoice.id,
            (Invoice.total == invoice.total) | (Invoice.invoice_number == invoice.invoice_number),
        )
        .limit(HISTORY_LIMIT)
    )
    return _keep(
        context, "get_similar_invoices", {"invoices": [dict(row._mapping) for row in rows]}
    )


def analyst_tools(
    context: ToolContext, vendor_id: uuid.UUID | None, invoice_id: uuid.UUID
) -> list[BaseTool]:
    """The four tools of the Exception Analyst. Vendor and invoice are fixed by code."""

    @tool("get_po")
    async def po(po_number: str) -> dict[str, Any]:
        """A purchase order with its lines, ordered quantities and agreed unit prices."""
        async with context.lock:
            return await get_po(context, po_number)

    @tool("get_grn")
    async def grn(po_number: str) -> dict[str, Any]:
        """Goods received notes for a purchase order: what was delivered, and when."""
        async with context.lock:
            return await get_grn(context, po_number)

    @tool("get_vendor_history")
    async def history() -> dict[str, Any]:
        """This vendor's last invoices and how often each exception reason occurred."""
        async with context.lock:
            return await get_vendor_history(context, vendor_id)

    @tool("get_similar_invoices")
    async def similar() -> dict[str, Any]:
        """Other invoices of this vendor with the same total or invoice number."""
        async with context.lock:
            return await get_similar_invoices(context, invoice_id)

    return [po, grn, history, similar]

"""Vendors, purchase orders and goods received notes (GRNs)."""

import uuid
from datetime import date
from decimal import Decimal

from sqlalchemy import CheckConstraint, ForeignKey, Numeric, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import (
    Base,
    CreatedAtMixin,
    Money,
    Quantity,
    Timestamp,
    UUIDMixin,
    one_of,
)
from app.models.enums import POStatus, VendorStatus


class Vendor(UUIDMixin, CreatedAtMixin, Base):
    __tablename__ = "vendors"
    __table_args__ = (
        one_of("status", tuple(VendorStatus)),
        # Only the last 4 digits are ever stored (G-03).
        CheckConstraint("bank_last4 ~ '^[0-9]{4}$'", name="bank_last4"),
    )

    name: Mapped[str]
    tax_id: Mapped[str | None] = mapped_column(unique=True)
    email: Mapped[str | None]
    bank_last4: Mapped[str | None]
    status: Mapped[str] = mapped_column(default=VendorStatus.ACTIVE, server_default="active")
    payment_terms_days: Mapped[int] = mapped_column(default=30, server_default="30")
    hold_until: Mapped[Timestamp | None]  # SD-3: 48h hold after a bank-detail change
    early_discount_pct: Mapped[Decimal | None] = mapped_column(Numeric(5, 4))  # 0.02 = 2%
    early_discount_days: Mapped[int | None]


class PurchaseOrder(UUIDMixin, CreatedAtMixin, Base):
    __tablename__ = "purchase_orders"
    __table_args__ = (one_of("status", tuple(POStatus)),)

    po_number: Mapped[str] = mapped_column(unique=True)
    vendor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("vendors.id"), index=True)
    status: Mapped[str] = mapped_column(default=POStatus.OPEN, server_default="open")
    order_date: Mapped[date]
    currency: Mapped[str] = mapped_column(default="USD", server_default="USD")

    vendor: Mapped[Vendor] = relationship()
    lines: Mapped[list["POLine"]] = relationship(
        back_populates="po", order_by="POLine.line_no", cascade="all, delete-orphan"
    )
    receipts: Mapped[list["GoodsReceipt"]] = relationship(
        back_populates="po", order_by="GoodsReceipt.received_date", cascade="all, delete-orphan"
    )


class POLine(UUIDMixin, CreatedAtMixin, Base):
    __tablename__ = "po_lines"
    __table_args__ = (UniqueConstraint("po_id", "line_no"),)

    po_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("purchase_orders.id", ondelete="CASCADE"))
    line_no: Mapped[int]
    sku: Mapped[str | None]
    description: Mapped[str]
    qty_ordered: Mapped[Quantity]
    unit_price: Mapped[Money]
    qty_invoiced: Mapped[Quantity] = mapped_column(default=Decimal(0), server_default="0")

    po: Mapped[PurchaseOrder] = relationship(back_populates="lines")


class GoodsReceipt(UUIDMixin, CreatedAtMixin, Base):
    __tablename__ = "goods_receipts"

    po_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("purchase_orders.id", ondelete="CASCADE"), index=True
    )
    grn_number: Mapped[str] = mapped_column(unique=True)
    received_date: Mapped[date]

    po: Mapped[PurchaseOrder] = relationship(back_populates="receipts")
    lines: Mapped[list["GRNLine"]] = relationship(
        back_populates="grn", cascade="all, delete-orphan"
    )


class GRNLine(UUIDMixin, CreatedAtMixin, Base):
    __tablename__ = "grn_lines"
    __table_args__ = (UniqueConstraint("grn_id", "po_line_id"),)

    grn_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("goods_receipts.id", ondelete="CASCADE"))
    po_line_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("po_lines.id", ondelete="CASCADE"), index=True
    )
    qty_received: Mapped[Quantity]

    grn: Mapped[GoodsReceipt] = relationship(back_populates="lines")

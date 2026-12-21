"""Invoices and everything attached to one invoice."""

import uuid
from datetime import date
from typing import Any

from sqlalchemy import CheckConstraint, ForeignKey, Index, Text, UniqueConstraint, func, text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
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
from app.models.enums import ApprovalDecision, EmailStatus, InvoiceSource, InvoiceStatus


class Invoice(UUIDMixin, CreatedAtMixin, Base):
    __tablename__ = "invoices"
    __table_args__ = (
        one_of("status", tuple(InvoiceStatus)),
        one_of("source", tuple(InvoiceSource)),
        # R-12. A detected duplicate is still saved, pointing at the original through
        # duplicate_of, so people can see it. Those rows are left out of the unique index.
        Index(
            "uq_invoices_vendor_id_invoice_number",
            "vendor_id",
            "invoice_number",
            unique=True,
            postgresql_where=text("vendor_id IS NOT NULL AND duplicate_of IS NULL"),
        ),
    )

    vendor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("vendors.id"), index=True)
    # As printed on the document; vendor_id is what the checks made of it.
    vendor_name: Mapped[str | None]
    vendor_tax_id: Mapped[str | None]
    invoice_number: Mapped[str | None]
    invoice_date: Mapped[date | None]
    due_date: Mapped[date | None]
    po_number: Mapped[str | None] = mapped_column(index=True)
    currency: Mapped[str | None]
    subtotal: Mapped[Money | None]
    tax: Mapped[Money | None]
    total: Mapped[Money | None]
    # Change only through transition_status() (CLAUDE.md hard rule 3).
    status: Mapped[str] = mapped_column(
        default=InvoiceStatus.RECEIVED, server_default="RECEIVED", index=True
    )
    source: Mapped[str] = mapped_column(default=InvoiceSource.UPLOAD, server_default="upload")
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    last_edited_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    accepted_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    accept_reason: Mapped[str | None]
    is_urgent: Mapped[bool] = mapped_column(default=False, server_default="false")
    field_confidence: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    duplicate_of: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("invoices.id"))
    updated_at: Mapped[Timestamp] = mapped_column(server_default=func.now(), onupdate=func.now())

    lines: Mapped[list["InvoiceLine"]] = relationship(
        order_by="InvoiceLine.line_no", cascade="all, delete-orphan"
    )


class InvoiceFile(UUIDMixin, CreatedAtMixin, Base):
    __tablename__ = "invoice_files"

    invoice_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("invoices.id", ondelete="CASCADE"), index=True
    )
    filename: Mapped[str]
    content_type: Mapped[str]
    size_bytes: Mapped[int]
    sha256: Mapped[str] = mapped_column(unique=True)  # R-02
    data: Mapped[bytes] = mapped_column(deferred=True)
    page_count: Mapped[int | None]


class InvoiceLine(UUIDMixin, CreatedAtMixin, Base):
    __tablename__ = "invoice_lines"
    __table_args__ = (UniqueConstraint("invoice_id", "line_no"),)

    invoice_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("invoices.id", ondelete="CASCADE"))
    line_no: Mapped[int]
    description: Mapped[str | None]
    qty: Mapped[Quantity | None]
    unit_price: Mapped[Money | None]
    line_total: Mapped[Money | None]
    matched_po_line_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("po_lines.id"))
    confidence: Mapped[dict[str, Any] | None] = mapped_column(JSONB)


class MatchResultRow(UUIDMixin, CreatedAtMixin, Base):
    __tablename__ = "match_results"

    invoice_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("invoices.id", ondelete="CASCADE"), index=True
    )
    passed: Mapped[bool]
    reason_codes: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default="{}")
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default="{}")


class InvoiceException(UUIDMixin, CreatedAtMixin, Base):
    __tablename__ = "exceptions"

    invoice_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("invoices.id", ondelete="CASCADE"), index=True
    )
    reason_code: Mapped[str]
    ai_summary: Mapped[str | None]
    suggested_action: Mapped[str | None]
    cited_numbers: Mapped[list[Any] | None] = mapped_column(JSONB)
    resolution: Mapped[str | None]
    resolved_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    resolved_at: Mapped[Timestamp | None]


class EmailDraftRow(UUIDMixin, CreatedAtMixin, Base):
    __tablename__ = "email_drafts"
    __table_args__ = (one_of("status", tuple(EmailStatus)),)

    invoice_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("invoices.id", ondelete="CASCADE"), index=True
    )
    to_email: Mapped[str]
    subject: Mapped[str]
    body: Mapped[str]
    status: Mapped[str] = mapped_column(default=EmailStatus.DRAFT, server_default="draft")
    approved_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    sent_at: Mapped[Timestamp | None]
    idempotency_key: Mapped[str | None] = mapped_column(unique=True)  # G-12


class Approval(UUIDMixin, CreatedAtMixin, Base):
    __tablename__ = "approvals"
    __table_args__ = (
        one_of("decision", tuple(ApprovalDecision)),
        CheckConstraint("level IN (1, 2)", name="level"),
    )

    invoice_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("invoices.id", ondelete="CASCADE"), index=True
    )
    approver_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    level: Mapped[int]
    decision: Mapped[str]
    comment: Mapped[str | None]

import uuid
from datetime import date
from typing import Any

from sqlalchemy import ForeignKey, Uuid
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, CreatedAtMixin, Money, UUIDMixin, one_of
from app.models.enums import BankTxnStatus


class BankStatement(UUIDMixin, CreatedAtMixin, Base):
    __tablename__ = "bank_statements"

    filename: Mapped[str]
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    row_count: Mapped[int]


class BankTransaction(UUIDMixin, CreatedAtMixin, Base):
    __tablename__ = "bank_transactions"
    __table_args__ = (one_of("status", tuple(BankTxnStatus)),)

    statement_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("bank_statements.id", ondelete="CASCADE"), index=True
    )
    txn_date: Mapped[date]
    amount: Mapped[Money]
    reference: Mapped[str | None]
    counterparty: Mapped[str | None]
    matched_invoice_ids: Mapped[list[uuid.UUID]] = mapped_column(ARRAY(Uuid), server_default="{}")
    status: Mapped[str] = mapped_column(default=BankTxnStatus.UNMATCHED, server_default="unmatched")
    suggestion: Mapped[dict[str, Any] | None] = mapped_column(JSONB)

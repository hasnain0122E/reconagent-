"""Operational tables: AI runs, audit log and rule settings."""

import uuid
from decimal import Decimal
from typing import Any

from sqlalchemy import BigInteger, ForeignKey, Index, Numeric, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, CreatedAtMixin, Timestamp, UUIDMixin, one_of
from app.models.enums import ActorType


class AgentRun(UUIDMixin, CreatedAtMixin, Base):
    __tablename__ = "agent_runs"

    invoice_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("invoices.id", ondelete="SET NULL"), index=True
    )
    graph: Mapped[str | None]
    agent: Mapped[str]
    model: Mapped[str]
    status: Mapped[str]
    tokens_in: Mapped[int] = mapped_column(default=0, server_default="0")
    tokens_out: Mapped[int] = mapped_column(default=0, server_default="0")
    cost_usd: Mapped[Decimal] = mapped_column(
        Numeric(10, 4), default=Decimal(0), server_default="0"
    )
    steps: Mapped[int] = mapped_column(default=0, server_default="0")
    trace_url: Mapped[str | None]
    started_at: Mapped[Timestamp] = mapped_column(server_default=func.now(), index=True)
    ended_at: Mapped[Timestamp | None]


class AuditLog(CreatedAtMixin, Base):
    """G-19: append-only. Write through services/audit.py::log(); a trigger blocks changes."""

    __tablename__ = "audit_log"
    __table_args__ = (
        one_of("actor_type", tuple(ActorType)),
        Index("ix_audit_log_entity_entity_id", "entity", "entity_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    actor_type: Mapped[str]
    actor_id: Mapped[str | None]
    entity: Mapped[str]
    entity_id: Mapped[str]
    action: Mapped[str]
    before: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    after: Mapped[dict[str, Any] | None] = mapped_column(JSONB)


class Setting(CreatedAtMixin, Base):
    __tablename__ = "settings"

    key: Mapped[str] = mapped_column(primary_key=True)
    # Decimals are stored as strings, so money never passes through a float.
    value: Mapped[Any] = mapped_column(JSONB)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    updated_at: Mapped[Timestamp] = mapped_column(server_default=func.now(), onupdate=func.now())

"""All tables. Import from here so Base.metadata is complete for Alembic."""

from app.models.bank import BankStatement, BankTransaction
from app.models.base import Base
from app.models.invoice import (
    Approval,
    EmailDraftRow,
    Invoice,
    InvoiceException,
    InvoiceFile,
    InvoiceLine,
    MatchResultRow,
)
from app.models.ops import AgentRun, AuditLog, Setting
from app.models.purchasing import GoodsReceipt, GRNLine, POLine, PurchaseOrder, Vendor
from app.models.user import User

__all__ = [
    "AgentRun",
    "Approval",
    "AuditLog",
    "BankStatement",
    "BankTransaction",
    "Base",
    "EmailDraftRow",
    "GRNLine",
    "GoodsReceipt",
    "Invoice",
    "InvoiceException",
    "InvoiceFile",
    "InvoiceLine",
    "MatchResultRow",
    "POLine",
    "PurchaseOrder",
    "Setting",
    "User",
    "Vendor",
]

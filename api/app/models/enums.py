"""Fixed value sets. Each one is also a CHECK constraint in the database."""

from enum import StrEnum


class Role(StrEnum):
    CLERK = "clerk"
    APPROVER = "approver"
    MANAGER = "manager"
    ADMIN = "admin"


class VendorStatus(StrEnum):
    ACTIVE = "active"
    INACTIVE = "inactive"
    ON_HOLD = "on_hold"


class POStatus(StrEnum):
    OPEN = "open"
    CLOSED = "closed"
    FULLY_INVOICED = "fully_invoiced"


class InvoiceStatus(StrEnum):
    RECEIVED = "RECEIVED"
    EXTRACTED = "EXTRACTED"
    MATCHED = "MATCHED"
    EXCEPTION = "EXCEPTION"
    PENDING_APPROVAL = "PENDING_APPROVAL"
    APPROVED_FOR_PAYMENT = "APPROVED_FOR_PAYMENT"
    PAID = "PAID"
    NEEDS_MANUAL = "NEEDS_MANUAL"
    UNKNOWN_VENDOR = "UNKNOWN_VENDOR"
    DISPUTED = "DISPUTED"
    REJECTED = "REJECTED"
    ON_HOLD = "ON_HOLD"


class InvoiceSource(StrEnum):
    UPLOAD = "upload"
    EMAIL = "email"


class EmailStatus(StrEnum):
    DRAFT = "draft"
    APPROVED = "approved"
    SENT = "sent"
    BLOCKED = "blocked"
    DISCARDED = "discarded"


class ApprovalDecision(StrEnum):
    APPROVE = "approve"
    REJECT = "reject"


class BankTxnStatus(StrEnum):
    UNMATCHED = "unmatched"
    SUGGESTED = "suggested"
    MATCHED = "matched"


class ActorType(StrEnum):
    USER = "user"
    AGENT = "agent"
    SYSTEM = "system"

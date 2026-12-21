"""Invoice lifecycle: which status may follow which.

This module only holds the rules. services/matching_service.py::transition_status() is the one
place that applies them to an invoice.
"""

from collections.abc import Iterable

from app.models.enums import InvoiceStatus as S
from app.schemas.matching import ReasonCode

ALLOWED_TRANSITIONS: dict[S, frozenset[S]] = {
    S.RECEIVED: frozenset({S.EXTRACTED, S.NEEDS_MANUAL}),
    S.EXTRACTED: frozenset({S.MATCHED, S.EXCEPTION, S.UNKNOWN_VENDOR, S.ON_HOLD, S.NEEDS_MANUAL}),
    S.MATCHED: frozenset({S.PENDING_APPROVAL, S.EXTRACTED}),
    # Back to EXTRACTED = a person corrected the fields, so every check runs again.
    S.EXCEPTION: frozenset(
        {S.EXTRACTED, S.PENDING_APPROVAL, S.DISPUTED, S.REJECTED, S.NEEDS_MANUAL}
    ),
    S.PENDING_APPROVAL: frozenset({S.APPROVED_FOR_PAYMENT, S.REJECTED}),
    S.APPROVED_FOR_PAYMENT: frozenset({S.PAID}),
    S.NEEDS_MANUAL: frozenset({S.EXTRACTED, S.REJECTED}),
    S.UNKNOWN_VENDOR: frozenset({S.EXTRACTED, S.REJECTED}),
    S.ON_HOLD: frozenset({S.EXTRACTED, S.REJECTED}),
    S.DISPUTED: frozenset({S.EXTRACTED, S.REJECTED}),
    S.PAID: frozenset(),
    S.REJECTED: frozenset(),
}


def can_transition(current: str, new: str) -> bool:
    return S(new) in ALLOWED_TRANSITIONS[S(current)]


def status_after_checks(codes: Iterable[ReasonCode]) -> S:
    """R-10, R-11, R-20: the status that follows from the failed checks."""
    failed = set(codes)
    if ReasonCode.UNKNOWN_VENDOR in failed:
        return S.UNKNOWN_VENDOR
    if ReasonCode.VENDOR_BLOCKED in failed:
        return S.ON_HOLD
    return S.EXCEPTION if failed else S.MATCHED

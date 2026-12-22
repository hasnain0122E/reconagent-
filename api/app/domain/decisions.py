"""R-22, R-25, R-27, G-11: who may take which human decision on an invoice. Rules only."""

from collections.abc import Iterable

from app.models.enums import Role
from app.schemas.matching import ReasonCode

STAFF = (Role.CLERK, Role.APPROVER, Role.MANAGER)
# R-22 and the roles table: accepting an exception is a manager decision. A clerk who has
# checked low-confidence fields confirms them by saving the fields instead.
EXCEPTION_ACTIONS: dict[str, tuple[Role, ...]] = {
    "accept": (Role.MANAGER,),
    "dispute": STAFF,
    "reject": (Role.APPROVER, Role.MANAGER),
}
EMAIL_ACTIONS: dict[str, tuple[Role, ...]] = {
    "send": (Role.APPROVER, Role.MANAGER),  # R-25
    "discard": STAFF,
}
PAYMENT_ACTIONS: dict[str, tuple[Role, ...]] = {
    "approve": (Role.APPROVER, Role.MANAGER),  # limits are checked by can_approve
    "reject": (Role.APPROVER, Role.MANAGER),
}
ACTIONS = {
    "exception_decision": EXCEPTION_ACTIONS,
    "email_approval": EMAIL_ACTIONS,
    "payment_approval": PAYMENT_ACTIONS,
}
# These cannot be accepted: paying them would pay a duplicate or an unknown or blocked vendor.
NEVER_ACCEPT = frozenset(
    {ReasonCode.DUPLICATE, ReasonCode.UNKNOWN_VENDOR, ReasonCode.VENDOR_BLOCKED}
)
MIN_REASON_LENGTH = 5


def check_decision(
    waiting_for: str,
    action: str,
    role: str,
    reason_codes: Iterable[str] = (),
    reason: str | None = None,
    emails_sent: int = 0,
    max_emails: int = 3,
) -> str | None:
    """Why this decision is not allowed, or None. Approval limits are in approvals.py."""
    allowed = ACTIONS.get(waiting_for, {})
    if action not in allowed:
        return f"This invoice is not waiting for '{action}'"
    if role not in allowed[action]:
        return "Your role cannot do this"
    if waiting_for != "exception_decision":
        return None
    if action == "accept":
        blocked = NEVER_ACCEPT.intersection(reason_codes)
        if blocked:
            return f"{', '.join(sorted(blocked))} cannot be accepted"
        if len((reason or "").strip()) < MIN_REASON_LENGTH:
            return "A written reason is required to accept an exception"  # R-22
    if action == "dispute" and emails_sent >= max_emails:
        return f"{max_emails} dispute emails were already sent; a manager has to take over"  # R-27
    return None

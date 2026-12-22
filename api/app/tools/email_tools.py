"""Dispute email templates (R-24). Stored in `settings` under `email_templates`, else these."""

from sqlalchemy import select

from app.domain.decisions import STAFF
from app.models import Setting
from app.schemas.matching import ReasonCode
from app.tools.context import ToolContext

TEMPLATES_KEY = "email_templates"
GENERAL = (
    "Explain which part of invoice {invoice_number} does not agree with our records, give the "
    "figures from the facts, and ask the vendor to confirm or send a corrected invoice."
)
DEFAULT_TEMPLATES: dict[str, str] = {
    ReasonCode.PRICE_VARIANCE: (
        "Invoice {invoice_number} bills a unit price that differs from the price agreed on "
        "purchase order {po_number}. Quote both prices for each affected line and ask for a "
        "corrected invoice or a credit note."
    ),
    ReasonCode.QTY_EXCEEDS_RECEIPT: (
        "Invoice {invoice_number} bills more units than we have received on purchase order "
        "{po_number}. Quote the invoiced and received quantities and ask the vendor to bill only "
        "what was delivered, or to send proof of delivery."
    ),
    ReasonCode.TOTAL_VARIANCE: (
        "The total of invoice {invoice_number} differs from the amount expected from purchase "
        "order {po_number}. Quote both totals and ask for an explanation or a corrected invoice."
    ),
    ReasonCode.UNORDERED_ITEM: (
        "Invoice {invoice_number} contains items that are not on purchase order {po_number}. "
        "Name the lines and ask the vendor to remove them or provide the order reference."
    ),
}


async def get_email_template(context: ToolContext, reason_codes: list[str]) -> str:
    """The template text for these reasons, with placeholders still in it."""
    await context.authorize("get_email_template", {"reason_codes": reason_codes}, *STAFF)
    stored = await context.session.scalar(select(Setting.value).where(Setting.key == TEMPLATES_KEY))
    templates = DEFAULT_TEMPLATES | (stored or {})
    parts = [templates[code] for code in reason_codes if code in templates]
    return "\n".join(dict.fromkeys(parts)) or GENERAL

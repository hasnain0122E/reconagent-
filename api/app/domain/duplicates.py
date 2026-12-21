# Adapted from mshojaei77/invoice-to-pay-agent (MIT)
"""R-12 exact duplicates and R-13 near duplicates."""

import re
import uuid
from collections.abc import Sequence
from dataclasses import dataclass

from app.schemas.matching import ExistingInvoice, ReasonCode


@dataclass(frozen=True)
class DuplicateResult:
    reason: ReasonCode | None = None
    invoice_id: uuid.UUID | None = None  # the earlier invoice


def normalize_invoice_number(number: str) -> str:
    """Upper-case, no spaces or dashes, no leading zeros: "inv-0042" and "INV 42" are equal."""
    compact = re.sub(r"[\s\-\u2010-\u2015]", "", number).upper()
    return re.sub(r"(?<![0-9])0+(?=[0-9])", "", compact)


def check_duplicates(
    candidate: ExistingInvoice, existing: Sequence[ExistingInvoice], near_dup_days: int = 7
) -> DuplicateResult:
    if not candidate.invoice_number:
        return DuplicateResult()
    others = [
        other
        for other in existing
        if other.id != candidate.id
        and other.vendor_id == candidate.vendor_id
        and other.invoice_number
    ]
    for other in others:
        if other.invoice_number == candidate.invoice_number:
            return DuplicateResult(ReasonCode.DUPLICATE, other.id)

    number = normalize_invoice_number(candidate.invoice_number)
    for other in others:
        if (
            candidate.total is not None
            and candidate.total == other.total
            and candidate.invoice_date is not None
            and other.invoice_date is not None
            and abs((candidate.invoice_date - other.invoice_date).days) <= near_dup_days
            and normalize_invoice_number(other.invoice_number or "") == number
        ):
            return DuplicateResult(ReasonCode.NEAR_DUPLICATE, other.id)
    return DuplicateResult()

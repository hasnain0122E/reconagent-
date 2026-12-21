"""R-09 to R-11: find the vendor by tax ID, then by similar name. Never creates one."""

import re
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from rapidfuzz import fuzz, utils

from app.schemas.invoice import InvoiceExtract
from app.schemas.matching import VendorRecord

MIN_NAME_SCORE = 90


@dataclass(frozen=True)
class VendorMatch:
    vendor_id: uuid.UUID | None = None
    method: Literal["tax_id", "name"] | None = None
    score: float = 0
    blocked: bool = False  # R-11


def _tax_key(tax_id: str | None) -> str:
    return re.sub(r"[^0-9A-Z]", "", (tax_id or "").upper())


def name_score(a: str, b: str) -> float:
    """0 to 100. Ignores case, punctuation and word order."""
    return fuzz.token_sort_ratio(a, b, processor=utils.default_process)


def match_vendor(extract: InvoiceExtract, vendors: Sequence[VendorRecord]) -> VendorMatch:
    def found(vendor: VendorRecord, method: Literal["tax_id", "name"], score: float) -> VendorMatch:
        return VendorMatch(vendor.id, method, score, blocked=vendor.status != "active")

    tax_key = _tax_key(extract.vendor_tax_id)
    if tax_key:
        for vendor in vendors:
            if _tax_key(vendor.tax_id) == tax_key:
                return found(vendor, "tax_id", 100)

    if not extract.vendor_name:
        return VendorMatch()
    scored = sorted(
        ((name_score(extract.vendor_name, vendor.name), vendor) for vendor in vendors),
        key=lambda pair: pair[0],
        reverse=True,
    )
    if not scored or scored[0][0] < MIN_NAME_SCORE:
        return VendorMatch()
    if len(scored) > 1 and scored[0][0] == scored[1][0]:
        return VendorMatch()  # Two equally good vendors: a person has to choose.
    return found(scored[0][1], "name", scored[0][0])

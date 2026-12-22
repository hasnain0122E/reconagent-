"""G-07, R-26: what a dispute email may not contain, and who it may go to."""

import re

from app.guardrails.pii import mask_bank_numbers

_RULES: dict[str, list[str]] = {
    "bank details": [
        r"\b(?:iban|swift|bic|routing|sort code|account (?:number|no\.?|details))\b",
        r"\bbank (?:details|account)\b",
    ],
    "a payment promise": [
        r"\b(?:will|shall|are going to|guarantee to)\s+(?:be\s+)?"
        r"(?:pay|paid|transfer|remit|settle)",
        r"\bpayment (?:will|is guaranteed|by|on|within)\b",
        r"\b(?:paid|pay you) (?:by|on|within|before)\b",
    ],
    "a threat": [
        r"\b(?:legal action|lawyer|attorney|lawsuit|sue|court|blacklist|penalt(?:y|ies))\b",
        r"\b(?:terminate|cancel) (?:our|the) (?:contract|relationship|agreement)\b",
    ],
    "an internal note": [
        r"\b(?:internal(?:ly)?|confidential|do not forward|between us|note to self|todo|tbd)\b",
        r"\b(?:our margin|approval limit|budget)\b",
    ],
}
RULES = {
    name: [re.compile(p, re.IGNORECASE) for p in patterns] for name, patterns in _RULES.items()
}


def email_problems(subject: str, body: str, to_email: str, vendor_email: str | None) -> list[str]:
    """Empty when the email may be shown for approval."""
    problems = []
    if not vendor_email or to_email.strip().lower() != vendor_email.strip().lower():
        problems.append("The recipient must be the vendor's email on file")
    text = f"{subject}\n{body}"
    if mask_bank_numbers(text) != text:
        problems.append("It contains an account number")
    for name, patterns in RULES.items():
        if any(pattern.search(text) for pattern in patterns):
            problems.append(f"It contains {name}")
    return problems

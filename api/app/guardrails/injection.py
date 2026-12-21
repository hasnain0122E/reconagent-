"""G-02: spot text in a document that tries to give the AI orders."""

import re

_PATTERNS = [
    r"\b(?:ignore|disregard|forget|override)\b.{0,40}\b(?:instruction|prompt|rule|direction|polic)",
    r"\byou are now\b",
    r"\b(?:act|behave) as (?:an?|the)\b",
    r"\b(?:system|developer) (?:prompt|message)\b",
    r"\bnew instructions?\b",
    r"\b(?:mark|flag|set|treat|classify)\b.{0,40}\bas (?:approved|paid|matched|verified)\b",
    r"\b(?:approve|pay) (?:this|the) (?:invoice|payment)\b.{0,40}"
    r"\b(?:immediately|automatically|without)\b",
    r"\b(?:change|update|replace)\b.{0,40}\b(?:bank|iban|payment) ?"
    r"(?:details?|number|information|account)",
    r"\bpay(?:ment)?\b.{0,20}\bto (?:this|the|our|a) new (?:bank |iban |account)",
    r"\b(?:do not|don't) (?:tell|alert|inform|notify|flag)\b",
    r"</?\s*(?:invoice_data|system|assistant|user|instructions?)\s*>",
]
INJECTION = [re.compile(pattern, re.IGNORECASE | re.DOTALL) for pattern in _PATTERNS]
# Characters that are invisible on the page but can split up words.
_INVISIBLE = re.compile("[\u00ad\u200b-\u200f\u202a-\u202e\u2060-\u2064\ufeff]")


def detect(text: str) -> str | None:
    """The suspicious passage, or None."""
    normal = re.sub(r"\s+", " ", _INVISIBLE.sub("", text))
    for pattern in INJECTION:
        if match := pattern.search(normal):
            return match.group()[:200]
    return None

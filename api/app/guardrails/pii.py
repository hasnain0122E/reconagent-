"""G-03: no full bank account number may reach a model."""

import re

IBAN = re.compile(r"\b[A-Z]{2}[0-9]{2}(?: ?[A-Z0-9]{4}){2,7}(?: ?[A-Z0-9]{1,3})?\b")
LONG_NUMBER = re.compile(r"(?<![\w.,-])[0-9]{8,20}(?![\w]|[.,][0-9])")
# Digits in groups, such as "1234 5678 9012". Only masked after a bank label, because in a table
# neighbouring columns look the same.
GROUPED_NUMBER = re.compile(r"(?<![\w.,-])[0-9]{2,6}(?:[ -][0-9]{2,6}){1,5}(?![\w]|[.,][0-9])")
ISO_DATE = re.compile(r"[0-9]{4}[ -][0-9]{2}[ -][0-9]{2}")

BANK_LABEL = re.compile(
    r"\b(?:account|acct|a/c|iban|bank|routing|sort code|swift|bic|aba|wire|remit)\b", re.I
)
# Long numbers that belong to the invoice and are needed for matching.
OTHER_LABEL = re.compile(
    r"\b(?:invoice|inv|po|p\.o\.|purchase order|order|tax|vat|ein|gst|phone|tel|fax|customer|"
    r"sku|item|date|ref|reference)\b",
    re.I,
)
LOOK_BACK = 60


def _mask(number: str) -> str:
    return "****" + re.sub(r"[^0-9A-Z]", "", number)[-4:]


def _iban_length(candidate: str) -> int:
    """Length of the valid IBAN at the start (mod-97 check), so a following word is kept."""
    for end in range(len(candidate), 14, -1):
        part = candidate[:end]
        compact = part.replace(" ", "")
        if part[-1] == " " or not 15 <= len(compact) <= 34:
            continue
        digits = "".join(str(int(char, 36)) for char in compact[4:] + compact[:4])
        if int(digits) % 97 == 1:
            return end
    return 0


def _last_label(text: str, start: int) -> str | None:
    """Which kind of label comes last before this position: "bank", "other" or none."""
    before = text[max(0, start - LOOK_BACK) : start]
    bank = max((match.end() for match in BANK_LABEL.finditer(before)), default=-1)
    other = max((match.end() for match in OTHER_LABEL.finditer(before)), default=-1)
    if bank == other:
        return None
    return "bank" if bank > other else "other"


def mask_bank_numbers(text: str) -> str:
    """Replace account numbers with ****1234. When unsure, mask."""

    def iban(match: re.Match[str]) -> str:
        value = match.group()
        length = _iban_length(value)
        if length:
            return _mask(value[:length]) + value[length:]
        # Not a valid IBAN. Still mask it if it is mostly digits, like a misprinted one.
        return _mask(value) if sum(char.isdigit() for char in value) >= 10 else value

    def long_number(match: re.Match[str]) -> str:
        if _last_label(match.string, match.start()) == "other":
            return match.group()
        return _mask(match.group())

    def grouped(match: re.Match[str]) -> str:
        value = match.group()
        digits = sum(char.isdigit() for char in value)
        if not 8 <= digits <= 20 or ISO_DATE.fullmatch(value):
            return value
        return _mask(value) if _last_label(match.string, match.start()) == "bank" else value

    text = IBAN.sub(iban, text)
    text = GROUPED_NUMBER.sub(grouped, text)
    return LONG_NUMBER.sub(long_number, text)

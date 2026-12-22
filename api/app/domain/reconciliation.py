"""R-32 and R-33: match bank debits to approved invoices. Exact amounts only."""

import re
import uuid
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import StrEnum

from app.domain.duplicates import normalize_invoice_number
from app.schemas.settings import RuleSettings

MAX_COMBINATIONS = 5  # more would not help the person choosing
MAX_STEPS = 200_000  # keeps a large vendor from blocking the server


@dataclass(frozen=True)
class BankLine:
    txn_date: date
    amount: Decimal  # negative = debit (money out)
    reference: str = ""
    counterparty: str = ""


@dataclass(frozen=True)
class PayableInvoice:
    id: uuid.UUID
    vendor_id: uuid.UUID
    vendor_name: str
    invoice_number: str
    total: Decimal
    due_date: date | None = None
    approved_on: date | None = None


class MatchKind(StrEnum):
    REFERENCE = "reference"  # exact amount and the reference names the invoice or vendor
    DATE_WINDOW = "date_window"  # exact amount, close to the approval or due date
    COMBINED = "combined"  # several invoices that add up exactly


@dataclass(frozen=True)
class Candidate:
    invoice_ids: tuple[uuid.UUID, ...]
    kind: MatchKind


def _squash(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", value.lower())


def _names_invoice(reference: str, invoice: PayableInvoice) -> bool:
    """Whole words only, so invoice "42" is not found inside "INV-1420"."""
    number = normalize_invoice_number(invoice.invoice_number)
    words = re.split(r"[\s,;:/#]+", reference)
    phrases = (
        "".join(words[start : start + size])
        for size in (1, 2, 3)
        for start in range(len(words) - size + 1)
    )
    if number and any(normalize_invoice_number(phrase) == number for phrase in phrases):
        return True
    vendor = _squash(invoice.vendor_name)
    return bool(vendor) and vendor in _squash(reference)


def match_bank_line(
    line: BankLine, approved_invoices: Sequence[PayableInvoice], settings: RuleSettings
) -> list[Candidate]:
    """R-32: reference matches if there are any, else date-window matches."""
    if line.amount >= 0:
        return []
    same_amount = [invoice for invoice in approved_invoices if invoice.total == -line.amount]
    by_reference = [
        Candidate((invoice.id,), MatchKind.REFERENCE)
        for invoice in same_amount
        if _names_invoice(line.reference, invoice)
    ]
    if by_reference:
        return by_reference

    window = settings.bank_date_window_days
    return [
        Candidate((invoice.id,), MatchKind.DATE_WINDOW)
        for invoice in same_amount
        if any(
            day is not None and abs((line.txn_date - day).days) <= window
            for day in (invoice.approved_on, invoice.due_date)
        )
    ]


def subset_sum_match(
    amount: Decimal, invoices: Sequence[PayableInvoice], max_n: int = 6
) -> list[Candidate]:
    """R-33: groups of 2 to max_n invoices of one vendor that add up exactly to the amount."""
    by_vendor: dict[uuid.UUID, list[PayableInvoice]] = defaultdict(list)
    for invoice in invoices:
        if 0 < invoice.total < amount:
            by_vendor[invoice.vendor_id].append(invoice)

    found: list[Candidate] = []
    steps = 0

    def search(
        pool: list[PayableInvoice], start: int, left: Decimal, chosen: tuple[uuid.UUID, ...]
    ) -> None:
        nonlocal steps
        for index in range(start, len(pool)):
            steps += 1
            if len(found) >= MAX_COMBINATIONS or steps > MAX_STEPS:
                return
            invoice = pool[index]
            slots = max_n - len(chosen)
            # Largest first: if even the biggest ones left cannot reach the amount, stop.
            if invoice.total * slots < left:
                return
            if invoice.total == left and chosen:
                found.append(Candidate((*chosen, invoice.id), MatchKind.COMBINED))
            elif invoice.total < left and slots > 1:
                search(pool, index + 1, left - invoice.total, (*chosen, invoice.id))

    for pool in by_vendor.values():
        search(sorted(pool, key=lambda i: i.total, reverse=True), 0, amount, ())
    return found


class LineOutcome(StrEnum):
    MATCHED = "matched"  # only a unique exact amount + reference (R-32 first pass)
    SUGGESTED = "suggested"  # a person confirms (R-32 second pass, R-33, ambiguous lines)
    UNMATCHED = "unmatched"


@dataclass(frozen=True)
class LineResult:
    outcome: LineOutcome
    candidates: tuple[Candidate, ...] = ()


def reconcile_line(
    line: BankLine, invoices: Sequence[PayableInvoice], settings: RuleSettings, max_n: int = 6
) -> LineResult:
    """The code pass for one bank line. Nothing near an amount ever matches: amounts are exact."""
    if line.amount >= 0:
        return LineResult(LineOutcome.UNMATCHED)
    single = match_bank_line(line, invoices, settings)
    if len(single) == 1 and single[0].kind == MatchKind.REFERENCE:
        return LineResult(LineOutcome.MATCHED, tuple(single))
    if single:  # date window, or the same amount for more than one invoice
        return LineResult(LineOutcome.SUGGESTED, tuple(single))
    combined = subset_sum_match(-line.amount, invoices, max_n)
    if combined:
        return LineResult(LineOutcome.SUGGESTED, tuple(combined))
    return LineResult(LineOutcome.UNMATCHED)


def payment_match_problem(
    amount: Decimal, invoices: Sequence[PayableInvoice], max_n: int = 6
) -> str | None:
    """Why these invoices cannot be what this debit paid, or None if they can (R-32, R-33).

    Every match, whoever proposed it, passes this check before it is saved.
    """
    if amount >= 0:
        return "Only money going out can pay invoices"
    if not invoices:
        return "No invoices were chosen"
    if len(invoices) > max_n:
        return f"At most {max_n} invoices can share one payment"
    if len({invoice.id for invoice in invoices}) < len(invoices):
        return "The same invoice is listed twice"
    if len({invoice.vendor_id for invoice in invoices}) > 1:
        return "One payment can only pay invoices of one vendor"
    total = sum((invoice.total for invoice in invoices), Decimal(0))
    if total != -amount:
        return f"The invoices add up to {total:,.2f}, but the payment is {-amount:,.2f}"
    return None

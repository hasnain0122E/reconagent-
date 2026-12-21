# 03 — Deterministic core (all business rules, no AI)

**Depends on:** 02. **Branch:** `spec/03-deterministic-core`

## Goal

Every business rule from `00-product.md` that does not need AI is implemented as pure, fully tested Python in `api/app/domain/`. This is the trusted core the AI is wrapped around.

## Porting step (do first, separate commit)

Reference repo cloned at `C:\dev\reference\invoice-to-pay-agent` (MIT). Read `docs/porting-notes.md`.
1. Copy its invoice/PO/receipt Pydantic schemas and matching/duplicate logic that fit this spec.
2. Add header `# Adapted from mshojaei77/invoice-to-pay-agent (MIT)`; add its license text to `THIRD_PARTY_NOTICES.md`.
3. Commit: `port: schemas and matching logic from invoice-to-pay-agent (MIT)`.
4. Then adapt it to this spec in later commits. If its code does not fit, write it fresh — do not force it.

## Requirements

### Schemas (`app/schemas/`)
- `InvoiceLineExtract(description, qty, unit_price, line_total)`, `InvoiceExtract(vendor_name, vendor_tax_id, invoice_number, invoice_date, due_date, po_number, currency, lines, subtotal, tax, total, field_confidence: dict[str, float])` — all optional except lines list; money as `Decimal`.
- `MatchResult(passed: bool, reason_codes: list[ReasonCode], line_results: list[LineMatch], expected_total, details: dict)`.
- `ReasonCode` enum: ARITHMETIC_MISMATCH, UNKNOWN_VENDOR, VENDOR_BLOCKED, DUPLICATE, NEAR_DUPLICATE, MISSING_PO, PO_NOT_FOUND, PRICE_VARIANCE, QTY_EXCEEDS_RECEIPT, TOTAL_VARIANCE, UNORDERED_ITEM, PO_EXHAUSTED, LOW_CONFIDENCE.

### Pure functions (no DB, no I/O — take data in, return results)
| Module | Function(s) | Rules |
|---|---|---|
| arithmetic.py | `recompute(extract) -> ArithmeticResult` | R-08 (Decimal, ROUND_HALF_UP, $0.01 tolerance) |
| vendors.py | `match_vendor(extract, vendors) -> VendorMatch` | R-09, R-10, R-11 |
| duplicates.py | `normalize_invoice_number(s)`, `check_duplicates(candidate, existing) -> DuplicateResult` | R-12, R-13 |
| matching.py | `price_within_tolerance`, `total_within_tolerance`, `three_way_match(invoice, po, grn_lines, settings) -> MatchResult` | R-14…R-20 |
| confidence.py | `low_confidence_fields(extract, threshold=0.80)` | R-06 |
| status.py | `ALLOWED_TRANSITIONS`, `can_transition(a, b)` | lifecycle |
| approvals.py | `can_approve(user, invoice, prior_approvals, settings) -> Decision(allowed, reason, needs_second)` | R-28, R-29, SD-1, SD-2 |
| urgency.py | `is_urgent(invoice, vendor, today)` | R-31 |
| reconciliation.py | `match_bank_line(line, approved_invoices, settings) -> list[Candidate]`, `subset_sum_match(amount, invoices, max_n=6)` | R-32, R-33 |

Line matching: match invoice line → PO line by SKU if the description contains one, else best fuzzy description match ≥ 85; unmatched → UNORDERED_ITEM.

Decisions where the rules were silent:
- Expected total (R-17) = PO price × invoiced quantity for matched lines + invoice tax.
- Shipping or discount lines that are not on the PO → `UNORDERED_ITEM`.
- Credit notes (negative total) and invoices in another currency than the PO → `TOTAL_VARIANCE`, never matched.
- Future invoice date, due date before invoice date, or a line without quantity or price → `LOW_CONFIDENCE` (a person confirms).
- A PO that belongs to another vendor → `PO_NOT_FOUND`.
- Received quantity is used up by other invoices in MATCHED, PENDING_APPROVAL, APPROVED_FOR_PAYMENT or PAID.
- Status after checks: UNKNOWN_VENDOR → `UNKNOWN_VENDOR`, VENDOR_BLOCKED → `ON_HOLD`, any other code → `EXCEPTION`.
- Over $20,000 the first approval comes from an approver, even above their own limit; the second from a manager.

### DB-facing wrapper (`app/services/matching_service.py`)
- `transition_status(session, invoice, new_status, actor)` — validates with `status.can_transition`, writes audit, uses an idempotency check (no-op if already in that status from the same action).
- `run_checks(session, invoice_id) -> MatchResult` — loads data, calls the pure functions, saves `match_results`, sets `MATCHED` or `EXCEPTION`.
- Temporary debug route `POST /debug/match` (admin only, removed in spec 05) taking an `InvoiceExtract` JSON.

## Acceptance criteria

- [x] Unit tests named after rules, e.g. `test_r15_price_3pct_over_is_variance`, covering T-01…T-11 and T-14 from the brief.
- [x] Hypothesis tests: recomputed totals always pass R-08; `normalize_invoice_number` is idempotent; tolerance functions are symmetric around the PO price.
- [x] Edge cases tested: credit note (negative total), zero-amount invoice, $0.01 rounding, partial delivery with two GRNs, two invoices exhausting one PO, discount and shipping lines, future-dated invoice, due date before invoice date.
- [x] `app/domain/` imports nothing from langchain/langgraph/agents (add a test that greps imports).
- [x] Coverage of `app/domain/` ≥ 90%.

## Tasks

- [x] Port commit
- [x] Schemas + ReasonCode
- [x] arithmetic, vendors, duplicates (+ tests)
- [x] matching (+ tests incl. edge cases)
- [x] status, approvals, urgency, confidence (+ tests)
- [x] reconciliation pure functions (+ tests)
- [x] matching_service + transition_status + debug route
- [x] import-boundary test, coverage check

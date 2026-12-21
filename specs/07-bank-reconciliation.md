# 07 — Bank reconciliation

**Depends on:** 06. **Branch:** `spec/07-bank-reconciliation`

## Goal

A bank statement CSV is matched to approved invoices: code first, AI suggestions only for leftovers, a human confirms every non-exact match, and matched invoices become `PAID`.

## Requirements

### Import (`POST /bank/statements`, approver+)
- CSV columns required: `date, amount, reference, counterparty` (amount negative = debit). Wrong columns/bad rows → 422 listing row numbers.
- Saves `bank_statements` + `bank_transactions` (status `unmatched`); starts `reconcile_graph` in background.

### Reconcile graph (`graphs/reconcile_graph.py`, thread_id = `bank-<statement_id>`)
1. `code_match` (code): for each debit, `domain.reconciliation`:
   - exact amount + reference contains invoice number or vendor name → `matched` immediately (R-32 first pass)
   - exact amount + date within 5 days of approval/due date → `suggested` (R-32 second pass)
   - subset sum (≤ 6 invoices, same vendor) equal to amount → `suggested` (R-33)
2. `ai_suggest` (AI, Reconciliation Assistant, small model): only for still-unmatched lines, given candidates from `find_candidate_invoices` (code pre-filtered by amount ±0 and vendor fuzzy ≥ 80). Output `list[MatchSuggestion(bank_txn_id, invoice_ids, reason)]`; `propose_payment_match` re-checks the sum in code before saving as `suggested`.
3. `await_confirmation` = `interrupt()`; resumed per line by `POST /bank/matches/{txn_id}/confirm` or `/reject` (approver+).
4. Confirmed → invoices `PAID` via `transition_status()` (R-35) + audit.

### Report (`GET /reports/reconciliation`)
- Unmatched debits; approved invoices not paid after 10 days (R-34); counts by status.

### UI (`/bank`)
- Upload CSV; tabs **Matched**, **Suggested** (with reason + "AI" badge when from the assistant, Confirm / Reject), **Unmatched**; report section.

### Seed
- `data/seed/bank_sample.csv` built from seeded approved invoices: 1 exact match with reference, 1 date-window match, 1 combined payment for 3 invoices, 1 near-match (off by $3, must NOT auto-match), 1 unknown debit, 1 amount matching two invoices (must be `suggested`, not auto-matched).
- Add `scripts/seed_demo_invoices.py` that creates some APPROVED_FOR_PAYMENT invoices directly (for demo/testing only).

## Acceptance criteria

- [ ] Sample CSV → exact one auto-matched; date-window and combined → suggested; near-match and unknown → unmatched; ambiguous → suggested with both candidates shown.
- [ ] Confirming → invoices `PAID`, audit rows written.
- [ ] AI never marks anything `matched` directly (test with a fake model that suggests a wrong sum → rejected by code).
- [ ] Unit tests for subset sum (incl. no-solution and too-many-invoices cases) and CSV validation.

## Tasks

- [ ] CSV import + validation
- [ ] reconcile graph (code pass, AI pass, interrupt)
- [ ] tools find_candidate_invoices, propose_payment_match
- [ ] confirm/reject routes + report route
- [ ] /bank page
- [ ] seed bank sample + demo invoices
- [ ] tests

# 00 — Product spec (source of truth)

Full narrative brief: `docs/brief.md` (copy of the "ReconAgent" Claude Doc). This file is the condensed, testable version.

## Problem

BrightLine Distribution (fictional): 85 staff, ~120 vendors, ~1,200 vendor invoices/month, 3-person finance team.
Invoices arrive as PDFs/photos, are typed into spreadsheets and checked by hand against purchase orders (PO) and goods received notes (GRN).
Result: ~160 staff hours/month, duplicate payments, missed price/quantity errors, late payments, no audit trail, no visibility.

ReconAgent: upload → AI extraction → deterministic checks → AI explanation of exceptions → human decisions → approved-for-payment export → bank reconciliation → dashboards.

## Out of scope

Moving real money, tax, payroll, receivables, currency conversion, real ERP integration (POs/GRNs come from seed CSVs), real vendor emails (Mailtrap only).

## Roles

| Role | Can | Cannot |
|---|---|---|
| clerk | upload, correct fields, resolve simple exceptions, request approval, draft emails | approve, send emails, edit vendors/limits |
| approver | clerk + approve ≤ $5,000, approve & send dispute emails, confirm bank matches | approve own uploads, approve above limit, edit rules |
| manager | approve any amount, accept exceptions with reason, manage vendors, all reports, chat | delete audit records |
| admin | users, roles, rule settings, budgets, models | approve invoices |

Separation of duties: SD-1 uploader/editor cannot approve the same invoice. SD-2 > $5,000 needs manager; > $20,000 needs approver then manager. SD-3 vendor bank-detail change needs manager and holds that vendor's invoices 48h.

## Invoice statuses

Main: `RECEIVED → EXTRACTED → MATCHED | EXCEPTION → PENDING_APPROVAL → APPROVED_FOR_PAYMENT → PAID`
Side: `NEEDS_MANUAL, UNKNOWN_VENDOR, DISPUTED, REJECTED, ON_HOLD`
Only `transition_status()` changes status.

## Business rules

Defaults are admin-editable settings.

**F1 Intake**
- R-01 Accept PDF/PNG/JPG, ≤ 10 MB, ≤ 20 pages; reject others with a clear message.
- R-02 SHA-256 file hash; same hash again → rejected as duplicate file.
- R-03 New invoice = `RECEIVED` + audit entry (who, when, source).
- R-04 Password-protected/unreadable → `NEEDS_MANUAL`.

**F2 Extraction**
- R-05 Output must validate as `InvoiceExtract`; retry once with the error; then `NEEDS_MANUAL`.
- R-06 Per-field confidence 0–1; required field < 0.80 → highlighted for human confirmation.
- R-07 Missing values are `null`, never guessed.
- R-08 Code recomputes line totals/subtotal/total; difference > $0.01 → `ARITHMETIC_MISMATCH`.

**F3 Vendor**
- R-09 Match by tax ID exact, then fuzzy name ≥ 90 (RapidFuzz).
- R-10 No match → `UNKNOWN_VENDOR`; never auto-create vendors.
- R-11 Vendor `inactive`/`on_hold` blocks the invoice.

**F4 Duplicates**
- R-12 Same vendor + same invoice number → blocked.
- R-13 Same vendor, same total, dates within 7 days, invoice numbers equal after normalising (upper-case, strip spaces/dashes/leading zeros) → flagged near-duplicate.

**F5 Matching (code only)**
- R-14 Invoice > $500 needs a PO number → else `MISSING_PO`.
- R-15 Unit price within min(2% of PO price, $5) per line → else `PRICE_VARIANCE`.
- R-16 Invoiced qty ≤ received qty (GRN) → else `QTY_EXCEEDS_RECEIPT`.
- R-17 Invoice total within min(1%, $25) of expected → else `TOTAL_VARIANCE`.
- R-18 Invoice line with no PO line → `UNORDERED_ITEM`.
- R-19 PO closed/fully invoiced → `PO_EXHAUSTED`.
- R-20 All pass → `MATCHED`; any fail → `EXCEPTION` with list of reason codes.

**F6 Exceptions**
- R-21 Each exception shows reason codes + AI explanation + suggested action, citing exact numbers from tool results.
- R-22 Resolve by fixing data, accepting with written reason (manager only if over tolerance), or disputing.
- R-23 AI may suggest, never resolve.

**F7 Dispute emails**
- R-24 Drafted from a template using only facts from the exception record.
- R-25 Saved as draft; sent only after an approver clicks Send; send tool checks for an approval row.
- R-26 Recipient = vendor email on file; AI cannot change it.
- R-27 Max 3 dispute emails per invoice, then escalate to manager.

**F8 Approval**
- R-28 Only `MATCHED` or manager-accepted invoices can be approved.
- R-29 Approval limits + SD-1/SD-2 apply.
- R-30 Approved → `APPROVED_FOR_PAYMENT`, included in payment CSV export.
- R-31 Due within 3 days, or early-payment discount expiring within 3 days → urgent.

**F9 Bank reconciliation**
- R-32 Import bank CSV; match debit to approved invoice by exact amount + vendor reference, then exact amount + 5-day date window.
- R-33 One payment for several invoices only if amounts sum exactly (max 6 invoices).
- R-34 Unmatched debits, and approved invoices unpaid after 10 days, are listed in the reconciliation report.
- R-35 Confirmed match → `PAID`.

**F10 Dashboard & assistant**
- R-36 Tiles: count by status, exceptions by reason, aging (0–30, 31–60, 61–90, 90+), average cycle time, touchless rate, AI cost this month.
- R-37 Insights Agent answers using read-only, parameterised report tools only. No raw SQL from the model.
- R-38 Every number in an AI answer comes from a tool result in the same run; UI shows the source tool.

## Guardrails

- G-01 File checks (R-01, R-02); no embedded scripts executed.
- G-02 Prompt-injection defence: invoice text inside `<invoice_data>` tags; regex + small-model classifier flags injection → `NEEDS_MANUAL`.
- G-03 Mask bank account numbers to last 4 before any LLM call.
- G-04 Chat refuses non-AP questions and write requests.
- G-05 Every agent output is a Pydantic model; retry once; fail safe to human.
- G-06 Grounding check: every number in AI text must appear in that run's tool outputs, else blocked.
- G-07 Email rules: no new bank details, no payment promises, no threats, no internal notes; recipient locked.
- G-08 Low-confidence fields need human confirmation.
- G-09 Per-agent tool allow-list.
- G-10 Role check inside every tool.
- G-11 `interrupt()` before approve, accept exception, send email, confirm bank match; resume carries user ID, limits re-checked.
- G-12 Idempotency keys on email send and status transitions.
- G-13 Report tools use a SELECT-only DB role, fixed queries, bound params, 500-row cap.
- G-14 Max 15 graph steps per run, max 3 tool calls per agent turn.
- G-15 Max 20,000 tokens per invoice run; monthly budget (default $20): ≥ 80% → small model only; 100% → AI paused, invoices → `NEEDS_MANUAL`.
- G-16 60 s timeout per LLM call, 2 retries with backoff, then fail safe.
- G-17 Same tool + same args twice in one run → stop.
- G-18 JWT auth, role checked on every route.
- G-19 Append-only `audit_log` for every status change, tool call, approval, email, override.
- G-20 Every agent run traced (LangSmith or Langfuse), linked from `agent_runs.trace_url`.
- G-21 API keys only in env vars.

## Agents and tools

| Agent | Model tier | Output | Allowed tools |
|---|---|---|---|
| Extraction | main (vision) | `InvoiceExtract` | `get_vendor_candidates` |
| Exception Analyst | main | `ExceptionAnalysis` | `get_po`, `get_grn`, `get_vendor_history`, `get_similar_invoices` |
| Communication | small | `EmailDraft` | `get_email_template`, `save_email_draft` |
| Reconciliation Assistant | small | `list[MatchSuggestion]` | `find_candidate_invoices`, `propose_payment_match` |
| Insights | main | `InsightAnswer` | `query_invoices`, `query_exceptions`, `aging_report`, `vendor_stats`, `cost_report` |

`send_vendor_email` is called by a graph node after human approval, never offered to an agent.
No agent can approve, change status, edit vendors, change bank details or change settings.

## KPIs (acceptance for the whole project)

Extraction field accuracy ≥ 95% on golden set · touchless rate ≥ 70% of clean invoices · 100% of planted duplicates caught · 0 bad invoices marked `MATCHED` · avg AI cost < $0.05/invoice · 100% of invoices with full audit trail.

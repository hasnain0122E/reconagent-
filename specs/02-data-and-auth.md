# 02 — Data model, migrations, auth and seed data

**Depends on:** 01. **Branch:** `spec/02-data-auth`

## Goal

All tables exist in Neon via Alembic, users can log in with a role, routes are protected by role, and realistic demo data is seeded.

## Requirements

### Tables (SQLAlchemy 2 models in `api/app/models/`, UUID primary keys, `created_at` timestamps)

| Table | Columns |
|---|---|
| users | id, email (unique), name, password_hash, role (clerk/approver/manager/admin), approval_limit NUMERIC(14,2), is_active |
| vendors | id, name, tax_id (unique, nullable), email, bank_last4, status (active/inactive/on_hold), payment_terms_days, hold_until, early_discount_pct, early_discount_days |
| purchase_orders | id, po_number (unique), vendor_id, status (open/closed/fully_invoiced), order_date, currency |
| po_lines | id, po_id, line_no, sku, description, qty_ordered NUMERIC, unit_price NUMERIC(14,2), qty_invoiced NUMERIC default 0 |
| goods_receipts | id, po_id, grn_number, received_date |
| grn_lines | id, grn_id, po_line_id, qty_received NUMERIC |
| invoices | id, vendor_id (nullable), vendor_name, vendor_tax_id (both as printed), invoice_number, invoice_date, due_date, po_number, currency, subtotal, tax, total, status, source (upload/email), uploaded_by, last_edited_by, accepted_by, accept_reason, is_urgent, field_confidence JSONB, duplicate_of (nullable), created_at, updated_at |
| invoice_files | id, invoice_id, filename, content_type, size_bytes, sha256 (unique), data BYTEA, page_count |
| invoice_lines | id, invoice_id, line_no, description, qty, unit_price, line_total, matched_po_line_id, confidence JSONB |
| match_results | id, invoice_id, passed bool, reason_codes TEXT[], details JSONB, created_at |
| exceptions | id, invoice_id, reason_code, ai_summary, suggested_action, cited_numbers JSONB, resolution, resolved_by, resolved_at |
| email_drafts | id, invoice_id, to_email, subject, body, status (draft/approved/sent/blocked), approved_by, sent_at, idempotency_key (unique) |
| approvals | id, invoice_id, approver_id, level (1/2), decision (approve/reject), comment, created_at |
| bank_transactions | id, statement_id, txn_date, amount, reference, counterparty, matched_invoice_ids UUID[], status (unmatched/suggested/matched), suggestion JSONB |
| bank_statements | id, filename, uploaded_by, row_count, created_at |
| agent_runs | id, invoice_id (nullable), graph, agent, model, status, tokens_in, tokens_out, cost_usd NUMERIC(10,4), steps, trace_url, started_at, ended_at |
| audit_log | id BIGSERIAL, actor_type (user/agent/system), actor_id, entity, entity_id, action, before JSONB, after JSONB, created_at |
| settings | key (PK), value JSONB, updated_by, updated_at — holds tolerances, limits, budgets |

### Database rules
- Unique `(vendor_id, invoice_number)` where vendor_id is not null and duplicate_of is null (R-12). A detected duplicate is saved with `duplicate_of` set, so people can see it.
- Unique `invoice_files.sha256` (R-02).
- CHECK constraint on `invoices.status` with all 12 statuses from `00-product.md`.
- Migration that creates role `reconagent_ro` with SELECT only (password from env `REPORTS_DB_PASSWORD`) — used later by report tools (G-13). Access is granted per table; `users.password_hash` and `invoice_files` are never readable. If Neon role creation via SQL is not allowed on the plan, document creating it in the Neon console instead.
- App code never issues UPDATE/DELETE on `audit_log` (enforced by a repository function that only inserts, and by a trigger that rejects UPDATE, DELETE and TRUNCATE; add tests).

### Auth
- `POST /auth/login` (email, password) → `{access_token, user: {id, name, role}}`; JWT HS256 with `sub`, `role`, `exp`.
- `GET /auth/me`.
- Dependency `current_user` and `require_roles(*roles)`.
- Passwords hashed with Argon2 (pwdlib).
- The role is read from the database on every request, so a disabled user or changed role applies at once.

### Settings service
- `services/settings.py` with typed getters and defaults: price_tolerance_pct=0.02, price_tolerance_abs=5, total_tolerance_pct=0.01, total_tolerance_abs=25, po_required_over=500, approver_limit=5000, dual_approval_over=20000, near_dup_days=7, bank_date_window_days=5, unpaid_alert_days=10, monthly_ai_budget_usd=20.
- `GET /settings` (any logged-in user), `PUT /settings` (admin only).
- `users.approval_limit` wins over `approver_limit` when it is set. Managers have no limit. `MONTHLY_AI_BUDGET_USD` is only the default for `monthly_ai_budget_usd`.

### Audit service
- `services/audit.py::log(session, actor_type, actor_id, entity, entity_id, action, before=None, after=None)`.

### Seed (`api/scripts/seed.py`, reads `data/seed/*.csv`, idempotent)
- 4 users: clerk@demo.local, approver@demo.local, manager@demo.local, admin@demo.local, password `Demo123!` (document in README; demo only).
- 20 vendors (2 inactive, 1 on_hold, 2 with similar names e.g. "BrightPak Ltd" / "Bright Pak Limited").
- 50 POs with 1–6 lines each; GRNs for 40 POs (some partial deliveries, 2 POs with two GRNs); 3 POs closed.
- Write the CSVs too (generate them with a small script `scripts/make_seed_csvs.py` using a fixed random seed).

## Acceptance criteria

- [x] `uv run alembic upgrade head` on an empty Neon branch creates all tables; `alembic downgrade base` works.
- [x] `uv run python -m scripts.seed` twice gives the same row counts (idempotent).
- [x] Login works for all 4 users; wrong password → 401.
- [x] Clerk calling `PUT /settings` → 403; admin → 200 and an audit row is written.
- [x] Tests: auth (login ok/bad, expired token), role guard, settings defaults, audit insert-only.

## Tasks

- [x] Models + Alembic env.py using `DATABASE_URL_DIRECT`
- [x] Initial migration + constraints + read-only role
- [x] Auth module + routes + tests
- [x] Settings service + routes + tests
- [x] Audit service + test
- [x] Seed CSV generator + seed script
- [x] `GET /vendors`, `GET /purchase-orders/{po_number}` (read-only, any logged-in user) for checking data

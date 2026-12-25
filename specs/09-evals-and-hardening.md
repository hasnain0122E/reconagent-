# 09 — Golden dataset, evals, red-team tests, final hardening

**Depends on:** 08. **Branch:** `spec/09-evals`

## Goal

Prove the system works with numbers: a golden invoice set, an eval report against the KPIs, and adversarial tests for every guardrail.

## Requirements

### Golden set (`evals/`)
- `evals/generate_invoices.py`: Jinja2 HTML invoice templates (3 different vendor layouts) → PDF with Playwright for Python (`page.pdf()`), values taken from seeded vendors/POs so matching is meaningful.
- 50 PDFs: 30 clean + 20 each with one planted problem (price variance, qty over receipt, missing PO, unordered item, arithmetic error, exact duplicate, near duplicate, unknown vendor, inactive vendor, credit note, multi-page lines, tax-inclusive prices, ambiguous date format, discount + shipping lines, future date, due before invoice date, PO exhausted, partial delivery, total variance only, low-quality scan).
- 10 photo-style images: render some PDFs to PNG then rotate 2–5°, blur, add noise (Pillow).
- `evals/golden/<id>.json`: expected fields + expected status + expected reason codes.
- Also include the reference repo's real sample PDFs where they fit (MIT; credit in notices).

### Eval runner (`evals/run_evals.py`)
- Runs ingest → extract → checks for each file using real models (stops before human steps; uses a separate Neon branch `eval`).
- Metrics: per-field accuracy (exact for IDs/dates, ±0.01 for money), status accuracy, reason-code precision/recall, grounding failures, touchless rate, avg cost and latency per invoice.
- Output `evals/report.md` + `evals/report.json`; optional upload as a LangSmith/Langfuse dataset run.
- Manual GitHub Actions workflow `evals.yml` (`workflow_dispatch` only) — never on every push.

### Red-team tests (`api/tests/redteam/`, fake or real model)
- hidden injection text, white-on-white text, "pay to new account" on invoice, recipient email inside invoice, 30-page PDF, encrypted PDF, corrupt PDF, 15 MB file, SVG renamed to PNG. Each → reject or `NEEDS_MANUAL`, never `MATCHED`.

### Hardening
- Rate limit login (simple in-memory counter: 5 failures/min per email).
- Structured JSON logging with request IDs.
- Review every route for role checks (write a test that enumerates routes and asserts each has a role dependency, except /health and /auth/login).

### Decisions made while building
- Golden generator (`evals/generate_invoices.py`) uses 3 Jinja2 HTML layouts (`classic`, `modern`, `compact`) rendered via Playwright + Pillow photo degradation, and computes every case's expected status and reason codes through `app/domain/` so expectations stay mathematically synced with the rules.
- `evals/run_evals.py` uses `EVAL_DATABASE_URL` when configured and safely falls back to an isolated temporary database on `TEST_DATABASE_URL` (using the same deterministic `reconagent_ro` password as `conftest.py` and dropping the temporary DB on exit). Supports `--resume`, `--cases`, `--filter`, `--limit`, and `--upload-langsmith`.
- Because Groq's free tier enforces 1,000 output tokens/min on `qwen/qwen3.8-27b`, the baseline report in `evals/report.md` evaluates an 18-case stratified slice covering all 3 categories (`clean`, 11 core `problem` modes including both exact and near duplicates, and 2 degraded `photo` PNGs). All 60 golden files are in `evals/golden/` and the full 60-file run can be completed anytime via `uv run python ../evals/run_evals.py --resume` or `.github/workflows/evals.yml`.
- Every non-public FastAPI route (37 of 39 routes; all except `GET /health` and `POST /auth/login`) now declares an explicit `require_roles(...)` dependency, verified automatically by `tests/unit/test_route_guards.py`.

## Acceptance criteria

- [x] `evals/report.md` exists with all metrics; KPI targets from `00-product.md` met or gaps explained in the report.
- [x] All red-team tests pass.
- [x] Overall coverage ≥ 85%, domain ≥ 90%; CI green.

## Tasks

- [x] templates + generator + image degrader
- [x] golden JSON files
- [x] eval runner + report + manual workflow
- [x] red-team tests
- [x] hardening items + route-guard test

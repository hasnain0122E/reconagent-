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

## Acceptance criteria

- [ ] `evals/report.md` exists with all metrics; KPI targets from `00-product.md` met or gaps explained in the report.
- [ ] All red-team tests pass.
- [ ] Overall coverage ≥ 85%, domain ≥ 90%; CI green.

## Tasks

- [ ] templates + generator + image degrader
- [ ] golden JSON files
- [ ] eval runner + report + manual workflow
- [ ] red-team tests
- [ ] hardening items + route-guard test

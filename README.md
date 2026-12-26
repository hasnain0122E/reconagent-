# ReconAgent

Agentic Accounts Payable and bank reconciliation for a fictional distributor (*BrightLine Distribution*).
AI reads PDFs/scans, explains exceptions, drafts dispute emails, and answers analytics questions; **pure Python code enforces every calculation, tolerance, permission, and status transition**; and **a human approves every payment, outgoing email, and uncertain bank match**.

---

## Live Demo

- **Web App (Vercel):** [https://reconagent-lovat.vercel.app](https://reconagent-lovat.vercel.app)
- **API Health (Render):** [https://reconagent-jp1h.onrender.com/health](https://reconagent-jp1h.onrender.com/health)

> Demo data only — sandbox Mailtrap SMTP is used and no real money is moved. On Render's free plan the first request after inactivity takes ~30–60s to wake.

### Demo Accounts (Password: `Demo123!`)

| Email | Role | Permissions |
|---|---|---|
| `clerk@demo.local` | **Clerk** | Upload invoices, correct extracted fields, dispute exceptions, edit email drafts |
| `approver@demo.local` | **Approver** | Clerk + approve invoices ≤ $5,000 (not own uploads), approve & send dispute emails, confirm bank matches |
| `manager@demo.local` | **Manager** | Approve any amount (dual approval > $20,000), accept exceptions with reason, manage vendors, payment CSV export, dashboard & Insights AI chat |
| `admin@demo.local` | **Admin** | Manage users, roles, tolerances/budgets, and inspect AI agent run logs & LangSmith traces (cannot approve invoices) |

---

## Problem Statement

BrightLine Distribution (85 staff, ~120 vendors, ~1,200 invoices/month, 3-person finance team) previously processed PDF and photo invoices manually into spreadsheets against purchase orders (POs) and goods received notes (GRNs) — consuming ~160 hours/month with duplicate payments, missed price/quantity variances, late payments, and no audit trail.

ReconAgent automates the intake, matching, exception triage, approval routing, and bank reconciliation lifecycle while keeping strict financial controls.

---

## Architecture

```mermaid
flowchart LR
    U["Finance User (Next.js App Router)"] -->|/api/proxy/*| API["FastAPI Backend (Render)"]
    API -->|Store PDFs & State| DB[("Neon Postgres + AsyncPostgresSaver")]
    API -->|BackgroundTasks| IG["Invoice LangGraph"]
    IG --> EXT["Extraction Agent (Vision)"]
    IG --> CORE["Pure Python Rules (Decimal Math, 3-Way Match, Dupes)"]
    CORE -->|Clean| HITL1["interrupt(): Payment Approval"]
    CORE -->|Variance| EA["Exception Analyst Agent (Grounded)"]
    EA --> HITL2["interrupt(): Fix / Accept / Dispute / Reject"]
    HITL2 -->|Dispute| COM["Communication Agent -> interrupt() -> Mailtrap"]
    API -->|CSV Import| BG["Bank Reconcile LangGraph"]
    BG --> REC["Code Match -> AI Suggest -> interrupt() -> PAID"]
    API -->|SELECT-only role reconagent_ro| INS["Dashboard & Insights Chat Agent (SSE)"]
```

### AI vs. Code vs. Human

| Responsibility | AI (Groq LLMs) | Pure Python (`app/domain/`) | Human (LangGraph `interrupt()`) |
|---|---|---|---|
| Read PDFs & rotated/scanned photos | Extracts `InvoiceExtract` with per-field confidence | Validates schema, hashes SHA-256, masks bank numbers, blocks prompt injection | Confirms low-confidence fields (< 0.80) or handles `NEEDS_MANUAL` |
| Arithmetic, vendor, duplicate & 3-way match | **Never touches math or rules** | Exact `Decimal` recomputation, RapidFuzz vendor match, duplicate/near-duplicate check, PO/GRN tolerances | Resolves unknown vendors or edits misread lines |
| Exceptions & dispute emails | Explains variances with grounded citations; drafts email from template | Verifies every number against tool outputs (G-06); locks recipient to vendor email on file (R-26) | Chooses Fix / Accept (manager + reason) / Dispute / Reject; edits & approves email send |
| Payment approval & bank reconciliation | Suggests ambiguous bank matches only | Enforces role limits, separation of duties (SD-1/SD-2/SD-3), exact amount & subset-sum matching | Approves payments, exports payment CSV, confirms bank matches → `PAID` |
| Executive analytics & chat | Answers plain-English AP questions via fixed tools | `reconagent_ro` SELECT-only role (G-13), 500-row cap, grounding check, write refusal (G-04) | Reviews KPIs, exports CSVs, inspects cited sources & traces |

---

## Evaluation Results (`evals/report.md`)

Evaluated on real Groq models (`qwen/qwen3.8-27b` + `openai/gpt-oss-20b`) across an 18-case stratified slice of the 60-file golden dataset (clean PDFs across 3 templates, planted variance/duplicate/vendor/credit-note cases, and degraded smartphone-photo PNGs):

| KPI (`specs/00-product.md`) | Target | Measured | Verdict |
|---|---|---|---|
| Extraction field accuracy | ≥ 95% | **98.3%** | **PASS** |
| Touchless rate (clean invoices) | ≥ 70% | **100.0%** | **PASS** |
| Planted duplicates caught | 100% | **100.0%** (exact + near) | **PASS** |
| Bad invoices marked `MATCHED` | 0 | **0** | **PASS** |
| Average AI cost / invoice | < $0.05 | **$0.0053** | **PASS** |
| Invoices with full audit trail | 100% | **100.0%** | **PASS** |
| Status accuracy / Reason-code F1 | — | **100.0% / 100.0%** | **PASS** |
| Grounding failures | 0 | **0 / 14 explanations** | **PASS** |

- **Automated test suite:** 455+ pytest tests passing (including 10 red-team adversarial tests, route-guard audit, JSON logging, and login rate limiting), **94% overall coverage**, **100% `app/domain` coverage**.
- See full report in [`evals/report.md`](evals/report.md) and architecture specs in [`specs/`](specs/).

---

## Local Setup

Needs: `uv`, Python 3.12, Node 22+, `pnpm`, and a Neon Postgres project (`dev` + `test` branches).

```bash
# 1. Backend
cd api
cp -n .env.example .env       # first time only; fill in Neon, Groq, Mailtrap, JWT_SECRET
uv sync
uv run alembic upgrade head
uv run python -m scripts.seed
uv run python -m scripts.seed_demo_invoices
uv run uvicorn app.main:app --reload          # http://localhost:8000/docs

# 2. Frontend (second terminal)
cd web
cp -n .env.example .env.local
pnpm install
pnpm dev                                      # http://localhost:3000
```

> On Windows keep `--reload`: without it uvicorn picks an event loop incompatible with `psycopg` async.

### Useful Commands

```bash
# Backend checks & tests (from api/)
uv run ruff check .
uv run pytest -n 8 --dist worksteal --cov
uv run python -m scripts.reset_demo           # wipe operational rows & re-seed demo data

# Frontend checks & E2E (from web/)
pnpm gen:api                                  # regenerate lib/api-types.ts (API must be running)
pnpm lint && pnpm build
pnpm test:e2e                                 # Playwright smoke tests
```

---

## Deployment (Neon + Render + Vercel)

No Docker, Redis, Celery, or AWS/S3 required.

1. **Neon (`main` / production branch):**
   ```bash
   cd api
   # Point DATABASE_URL & DATABASE_URL_DIRECT at your Neon production branch temporarily:
   ALLOW_PRODUCTION=1 uv run alembic upgrade head
   ALLOW_PRODUCTION=1 uv run python -m scripts.seed
   ALLOW_PRODUCTION=1 uv run python -m scripts.seed_demo_invoices
   ```
   Migration `0003` automatically creates the read-only `reconagent_ro` role using `REPORTS_DB_PASSWORD`.

2. **Render (Backend API):**
   - Create a Web Service from this repo (or import [`render.yaml`](render.yaml)) with **Root Directory** `api`, **Build Command** `pip install uv && uv sync --frozen`, **Start Command** `uv run uvicorn app.main:app --host 0.0.0.0 --port $PORT`, and **Health Check Path** `/health`.
   - Set production env vars from `api/.env.example`, including `MONTHLY_AI_BUDGET_USD=5`, Mailtrap sandbox SMTP, and `CORS_ORIGINS=https://<your-app>.vercel.app`.

3. **Vercel (Frontend Web):**
   - Import this repo with **Root Directory** `web`, Framework **Next.js**, Package Manager **pnpm**.
   - Set `NEXT_PUBLIC_API_URL=https://<your-api>.onrender.com` and `API_URL=https://<your-api>.onrender.com` (and optionally `NEXT_PUBLIC_DEMO_PASSWORD=Demo123!`).
   - Because `/api/proxy/*` runs on Vercel, the `httpOnly` auth cookie stays first-party.

4. **Before a live demo:** run `ALLOW_PRODUCTION=1 uv run python -m scripts.reset_demo` against production to wipe test uploads and restore a clean demo state.

---

## Credits & License

- Released under the [MIT License](LICENSE).
- Deterministic schemas, three-way matching, and duplicate normalization ideas adapted from [`mshojaei77/invoice-to-pay-agent`](https://github.com/mshojaei77/invoice-to-pay-agent) (MIT) — see [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md).

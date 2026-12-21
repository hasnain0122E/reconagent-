# ReconAgent build plan: from cloning to deployment

Dec 21, 2026 · @Saima Yasmeen

This plan builds the system in the ReconAgent brief in 10 steps over about 8 weeks. It starts from the MIT-licensed invoice-to-pay-agent backend and adds Neon, a Next.js frontend, and the features none of the existing repos have.

**How it gets built:** Steps 2 to 9 are done with Claude Code using spec-driven development. Each step has a spec file with requirements, acceptance criteria and tasks in the `reconagent-kit` folder (`CLAUDE.md`, `specs/00` to `specs/10`, `docs/claude-code-workflow.md`). Deployment is Vercel + Render + Neon only: no Docker, Redis or AWS.

## Strategy: how each repo is used

You build your own repo and copy in only the parts that save time. You don’t build on top of someone else’s whole project. That way the structure matches your brief, the commit history shows your work, and licenses stay clean.

| Repo | License | How we use it | What we take |
| --- | --- | --- | --- |
| [mshojaei77/invoice-to-pay-agent](https://github.com/mshojaei77/invoice-to-pay-agent) | MIT | **Port code from it** | Pydantic invoice/PO schemas, matching and duplicate logic, LangGraph approval-interrupt pattern, sample PDFs, test ideas |
| [cdsaidev/ClearLedger-AP](https://github.com/cdsaidev/ClearLedger-AP) | MIT (check the LICENSE file before copying) | **UI reference** | Screen layouts for upload, invoice list and review queue; Next.js + TanStack Query patterns |
| [GRaghuNandanLal/tally-reconciliation-multi-agent-system](https://github.com/GRaghuNandanLal/tally-reconciliation-multi-agent-system) | None | **Read only, don’t copy code** | Ideas: number-grounding verifier, prompt-injection handling, SSE progress, hash-chained audit log |
| [pratyakshagarwal/Reconcile](https://github.com/pratyakshagarwal/Reconcile) | None stated | **Read only, don’t copy code** | Ideas: LangGraph PostgresSaver setup, `interrupt()` resume flow, JWT auth |

**Rules for reuse**

- Copy MIT code only, one module at a time. Put a header comment on each copied file: `# Adapted from mshojaei77/invoice-to-pay-agent (MIT)`.
- Keep a `THIRD_PARTY_NOTICES.md` file with the original MIT license texts.
- For repos with no license, read the code to learn the pattern, then write your own version. Don’t paste.
- Commit ported code in its own commit (“port: matching engine from invoice-to-pay-agent”), then change it in later commits. This makes your own work visible in the history.
- Before you start, confirm that your MIS instructor allows building on open-source code.

## Step 0: Install tools and create accounts (day 1)

Everything runs on Windows. Open PowerShell and install the tools with `winget`, then restart the terminal.

```powershell
winget install Git.Git
winget install Python.Python.3.12
winget install astral-sh.uv          # fast Python package manager
winget install OpenJS.NodeJS.LTS      # Node 22 or newer
winget install Microsoft.VisualStudioCode
npm install -g pnpm
```

Check the installs: `git --version`, `uv --version`, `node -v`, `pnpm -v`.

VS Code extensions: Python, Pylance, Ruff, ESLint, Tailwind CSS IntelliSense, Thunder Client (for API testing).

### Accounts to create (all have free tiers)

- [ ] **GitHub:** your repo, CI and portfolio
- [ ] **Neon:** Postgres database. Create project `reconagent` with branches `main` (production) and `dev`, plus a `test` branch for CI.
- [ ] **LLM provider:** one API key (OpenAI, Anthropic, Google, or Groq for a free option). You need one vision-capable model and one cheap small model.
- [ ] **LangSmith or Langfuse:** agent tracing
- [ ] **Mailtrap:** a fake inbox so dispute emails never reach real people
- [ ] **No file storage service needed:** invoice files are stored as bytes in a Neon table (`invoice_files`)
- [ ] **Vercel:** frontend hosting
- [ ] **Render or Railway:** backend hosting

Keep every key in a password manager. They go into `.env` files, which are never committed.

## Step 1: Create your repo and bring in the reference code (day 1)

You clone the reference repos into a separate folder outside your project. That way they never get committed by accident.

```powershell
# 1. Reference repos, read-only, outside your project
mkdir C:\dev\reference; cd C:\dev\reference
git clone https://github.com/mshojaei77/invoice-to-pay-agent.git
git clone https://github.com/cdsaidev/ClearLedger-AP.git
git clone https://github.com/GRaghuNandanLal/tally-reconciliation-multi-agent-system.git
git clone https://github.com/pratyakshagarwal/Reconcile.git

# 2. Your project
cd C:\dev
mkdir reconagent; cd reconagent
git init -b main
mkdir api, web, docs, data, evals
```

Create an empty repo named `reconagent` on GitHub (no README), then connect it:

```powershell
git remote add origin https://github.com/<your-username>/reconagent.git
```

### First files to add

- `.gitignore` covering `.env`, `.venv/`, `__pycache__/`, `node_modules/`, `.next/` and `uploads/`
- `README.md`, a one-paragraph problem statement for now
- `LICENSE` (MIT) and `THIRD_PARTY_NOTICES.md`
- `.env.example` listing every variable with no real values

### Before porting, spend half a day reading invoice-to-pay-agent

Run its own tests (`uv sync` then `uv run pytest`) and note down:

1. Where its Pydantic schemas live and which fields they use
2. Where the matching, duplicate and tolerance logic lives
3. How the LangGraph graph and approval interrupt are wired
4. Which sample PDFs and tests you can reuse

Write these notes in `docs/porting-notes.md`. You’ll use them in Steps 3 and 4.

### Branch workflow

`main` is always deployable. Work on `feat/<name>` branches, open a pull request to yourself, and let CI pass before you merge. One feature means one PR. This also makes a nice history for your portfolio.

## Folder structure

One repo, two apps: `api/` (Python) and `web/` (Next.js). Inside `api/`, the business rules (`domain/`) never import anything from the AI code (`agents/`). This keeps the math testable without an LLM.

```text
reconagent/
├─ api/                          # FastAPI + LangGraph backend
│  ├─ pyproject.toml             # uv project
│  ├─ alembic.ini
│  ├─ alembic/versions/          # DB migrations
│  ├─ app/
│  │  ├─ main.py                 # FastAPI app, routers, CORS
│  │  ├─ config.py               # pydantic-settings, reads .env
│  │  ├─ db.py                   # async engine + session (Neon)
│  │  ├─ models/                 # SQLAlchemy tables (users, vendors, invoices, ...)
│  │  ├─ schemas/                # Pydantic: InvoiceExtract, MatchResult, EmailDraft, ...
│  │  ├─ auth/                   # JWT, password hashing, role dependencies
│  │  ├─ domain/                 # PURE PYTHON, no LLM
│  │  │  ├─ matching.py          # two-way / three-way match, tolerances (R-14..R-20)
│  │  │  ├─ duplicates.py        # R-12, R-13
│  │  │  ├─ arithmetic.py        # R-08 recompute totals
│  │  │  ├─ vendors.py           # R-09..R-11 fuzzy match
│  │  │  ├─ status.py            # transition_status() state machine
│  │  │  ├─ approvals.py         # limits + separation of duties
│  │  │  └─ reconciliation.py    # bank matching R-32..R-35
│  │  ├─ agents/
│  │  │  ├─ llm.py               # model factory + cost router
│  │  │  ├─ prompts/             # one .md prompt per agent
│  │  │  ├─ extraction.py
│  │  │  ├─ exception_analyst.py
│  │  │  ├─ communication.py
│  │  │  ├─ reconciliation_assistant.py
│  │  │  └─ insights.py
│  │  ├─ tools/                  # LangChain tools, each with role check + audit
│  │  │  ├─ lookup_tools.py      # get_po, get_grn, get_vendor_history, ...
│  │  │  ├─ email_tools.py       # save_email_draft, send_vendor_email
│  │  │  └─ report_tools.py      # read-only report queries
│  │  ├─ graphs/
│  │  │  ├─ invoice_graph.py     # main LangGraph state machine
│  │  │  ├─ reconcile_graph.py
│  │  │  └─ checkpointer.py      # AsyncPostgresSaver on Neon
│  │  ├─ guardrails/             # injection filter, PII mask, grounding check, budgets
│  │  ├─ services/               # storage, email, audit, events (SSE)
│  │  └─ routers/                # auth, invoices, exceptions, emails, bank, reports, chat, runs, settings
│  ├─ scripts/seed.py            # demo vendors, POs, GRNs, users
│  └─ tests/
│     ├─ unit/                   # domain rules
│     ├─ tools/
│     ├─ graph/                  # fake LLM
│     └─ api/                    # httpx against Neon test branch
├─ web/                          # Next.js frontend
│  ├─ app/
│  │  ├─ (auth)/login/
│  │  └─ (app)/
│  │     ├─ dashboard/
│  │     ├─ invoices/ + invoices/[id]/
│  │     ├─ upload/
│  │     ├─ exceptions/
│  │     ├─ approvals/
│  │     ├─ bank/
│  │     ├─ assistant/            # Insights chat
│  │     └─ admin/ (users, rules, runs)
│  ├─ components/                # shadcn/ui + app components
│  ├─ lib/api.ts                 # typed API client (generated from OpenAPI)
│  └─ lib/auth.ts
├─ evals/
│  ├─ golden/                    # 60 synthetic invoices + expected JSON
│  ├─ generate_invoices.py       # HTML template -> PDF
│  └─ run_evals.py
├─ data/seed/                    # vendors.csv, pos.csv, grns.csv, bank_sample.csv
├─ docs/                         # brief, porting notes, diagrams, MIS report
├─ .github/workflows/ci.yml
├─ THIRD_PARTY_NOTICES.md
└─ README.md
```

## Step 2: Backend foundation (week 1)

By the end of this step you can log in as each role through the API and see seeded vendors and POs in Neon.

### 2.1 Create the Python project

```powershell
cd api
uv init --app --python 3.12
uv add fastapi "uvicorn[standard]" pydantic pydantic-settings "sqlalchemy[asyncio]" "psycopg[binary,pool]" alembic python-multipart "pyjwt" "pwdlib[argon2]" rapidfuzz pymupdf sse-starlette httpx
uv add langchain langchain-core langgraph langgraph-checkpoint-postgres langsmith
uv add langchain-openai        # or langchain-anthropic / langchain-google-genai / langchain-groq
uv add --dev pytest pytest-asyncio pytest-cov hypothesis ruff mypy
```

Using `psycopg` (version 3) for both SQLAlchemy and the LangGraph checkpointer means one database driver.

### 2.2 Connect to Neon

In the Neon console, copy two connection strings for the `dev` branch: the **pooled** one (host contains `-pooler`) for the app, and the **direct** one for Alembic migrations.

```text
# api/.env
DATABASE_URL=postgresql+psycopg://user:pass@ep-xxx-pooler.region.aws.neon.tech/reconagent?sslmode=require
DATABASE_URL_DIRECT=postgresql+psycopg://user:pass@ep-xxx.region.aws.neon.tech/reconagent?sslmode=require
JWT_SECRET=change-me
LLM_PROVIDER=openai
LLM_MODEL_MAIN=...
LLM_MODEL_SMALL=...
OPENAI_API_KEY = ...
LANGSMITH_API_KEY = ...
LANGSMITH_TRACING=true
MONTHLY_AI_BUDGET_USD=20
```

`app/config.py` loads these with `pydantic-settings`. `app/db.py` creates one async engine and a `get_session` dependency.

### 2.3 Tables and migrations

1. Write the 15 SQLAlchemy models from section 7 of the brief in `app/models/`. Use `Numeric(14, 2)` for money and `ARRAY` / `JSONB` where listed.
2. Add the database-level rules: unique `(vendor_id, invoice_number)`, unique `file_hash`, a check constraint on `status`.
3. `uv run alembic init alembic`, point `env.py` at `DATABASE_URL_DIRECT` and your models’ metadata, then:

```powershell
uv run alembic revision --autogenerate -m "initial schema"
uv run alembic upgrade head
```

4. Make `audit_log` append-only: a migration that runs `REVOKE UPDATE, DELETE ON audit_log FROM <app_role>`.

### 2.4 Auth and roles

- `POST /auth/login` returns a JWT with `sub` (user id) and `role`.
- A dependency `require_role("approver", "manager")` protects routes.
- Passwords are hashed with Argon2 (`pwdlib`).

### 2.5 Seed data

`scripts/seed.py` loads CSVs from `data/seed/`: 4 demo users (one per role), 20 vendors, 50 POs with lines, GRNs for 40 of them (leave 10 without receipts so you can test R-16). Run with `uv run python -m scripts.seed`.

### 2.6 Run it

```powershell
uv run uvicorn app.main:app --reload
```

Open `http://localhost:8000/docs`. FastAPI’s built-in Swagger page is your test console until the frontend exists.

**Done when:** login works for all 4 roles, a clerk gets 403 on a manager route, and `GET /vendors` returns seed data.

## Step 3: Deterministic core (weeks 2 to 3)

Build every business rule in plain Python before any AI exists. This is the part that must never be wrong, and it is the easiest to test.

### 3.1 Port from invoice-to-pay-agent

Using your porting notes:

1. Copy its invoice / PO / delivery-note Pydantic models into `app/schemas/`. Rename to match the brief (`InvoiceExtract`, `InvoiceLine`, `MatchResult`), add `confidence` per field, and switch money fields to `Decimal`.
2. Copy its matching and duplicate logic into `app/domain/matching.py` and `duplicates.py`. Change it to read tolerances from settings and return reason codes (`PRICE_VARIANCE`, `QTY_EXCEEDS_RECEIPT`, `MISSING_PO`, `UNORDERED_ITEM`, `PO_EXHAUSTED`).
3. Copy any of its tests that still apply into `tests/unit/`.
4. Commit: `port: schemas and matching from invoice-to-pay-agent (MIT)`.

### 3.2 Write the rest yourself

| File | Rules | Notes |
| --- | --- | --- |
| `arithmetic.py` | R-08 | Recompute line totals, subtotal, tax, total with `Decimal`, round half-up to 2 places |
| `vendors.py` | R-09 to R-11 | Exact tax ID, then `rapidfuzz.fuzz.token_sort_ratio >= 90` |
| `duplicates.py` | R-12, R-13 | Normalize invoice numbers: uppercase, strip spaces, dashes, leading zeros |
| `status.py` | Lifecycle | A dict of allowed transitions; `transition_status()` raises on anything else and writes an audit row |
| `approvals.py` | R-28, R-29, section 3 | `can_approve(user, invoice)` returns allowed + reason |
| `reconciliation.py` | R-32 to R-35 | Exact amount + reference, then amount + 5-day window, then subset-sum for one payment covering several invoices (cap at 6 invoices) |

Example of the tolerance rule (R-15):

```python
def price_within_tolerance(inv: Decimal, po: Decimal, pct=Decimal("0.02"), abs_cap=Decimal("5")) -> bool:
    allowed = min(po * pct, abs_cap)
    return abs(inv - po) <= allowed
```

### 3.3 Test as you go

Each rule gets tests T-01 to T-15 from the brief plus Hypothesis property tests (for example, “a total recomputed from its own lines always passes R-08”). Aim for 90% coverage on `app/domain/`.

```powershell
uv run pytest tests/unit --cov=app/domain
```

**Done when:** you can POST a hand-written invoice JSON to a temporary `/debug/match` endpoint and get the right status and reason codes for every test case.

## Step 4: Agents, tools and the LangGraph invoice graph (weeks 3 to 5)

Now the AI gets added around the core you already trust. Build in this order: model factory, tools, one agent at a time, then the graph that connects them.

### 4.1 Model factory and cost router (`agents/llm.py`)

- `get_model(tier: "main" | "small")` returns a LangChain chat model from settings, so changing provider is one line in `.env`.
- A callback counts tokens and cost per run and writes them to `agent_runs`. If the monthly spend passes 80% of budget, `get_model("main")` returns the small model; at 100% it raises `BudgetExceeded` (G-15).

### 4.2 Tools (`app/tools/`)

Each tool is a function with a Pydantic input and the `@tool` decorator. Inside each one: check the user’s role, run a fixed query or domain function, write an audit row, and return a compact dict. Build the tool catalogue from section 5 of the brief. `send_vendor_email` must look up an approval row first and refuse without one.

### 4.3 Agents (`app/agents/`)

| Agent | Build pattern | Key detail |
| --- | --- | --- |
| Extraction | `model.with_structured_output(InvoiceExtract)` | PyMuPDF text first; if a page has little text, send page images to the vision model. Wrap invoice text in `<invoice_data>` tags. |
| Exception Analyst | `create_react_agent` (from `langgraph.prebuilt`) with read tools, `response_format=ExceptionAnalysis` | Max 3 tool calls; prompt says to cite only numbers from tool results |
| Communication | Structured output `EmailDraft` + template from `get_email_template` | Recipient is set by code, not by the model |
| Reconciliation Assistant | Structured output list of `MatchSuggestion` | Gets candidates from code; code re-checks sums |
| Insights | `create_react_agent` with report tools only | Read-only DB role, 500-row cap |

Put each prompt in `agents/prompts/<agent>.md` so you can version and evaluate them.

### 4.4 Guardrails (`app/guardrails/`)

- `injection.py`: regex list + small-model yes/no classifier (G-02)
- `pii.py`: mask account numbers to last 4 digits (G-03)
- `grounding.py`: pull every number out of AI text and check it exists in that run’s tool outputs (G-06)
- `email_rules.py`: block bank details, payment promises, non-vendor recipients (G-07)
- `limits.py`: step counter, same-tool-same-args loop detection, timeouts (G-14, G-16, G-17)

### 4.5 The invoice graph (`app/graphs/invoice_graph.py`)

Follow the node list from section 5 of the brief. The skeleton:

```python
from langgraph.graph import StateGraph, START, END
from langgraph.types import interrupt, Command
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

g = StateGraph(InvoiceState)
g.add_node("ingest", ingest)
g.add_node("extract", extract)
g.add_node("validate_extract", validate_extract)
g.add_node("match", match_node)              # vendor + duplicates + three-way
g.add_node("analyze_exception", analyze_exception)
g.add_node("exception_decision", exception_decision)   # calls interrupt()
g.add_node("draft_email", draft_email)
g.add_node("email_approval", email_approval)           # calls interrupt()
g.add_node("send_email", send_email)
g.add_node("payment_approval", payment_approval)       # calls interrupt()

g.add_edge(START, "ingest")
g.add_edge("ingest", "extract")
g.add_edge("extract", "validate_extract")
g.add_conditional_edges("validate_extract", route_after_validate)  # retry once / manual / match
g.add_conditional_edges("match", lambda s: "payment_approval" if s["match_result"].passed else "analyze_exception")
# ... remaining edges as in the brief

def payment_approval(state):
    decision = interrupt({"type": "payment_approval", "invoice_id": state["invoice_id"]})
    # decision comes from the API; limits re-checked in code here
    return {"human_decision": decision["action"]}
```

At app startup, open `AsyncPostgresSaver.from_conn_string(...)` with a plain `postgresql://` Neon URL (no `+psycopg`), call `await checkpointer.setup()` once, and compile with `g.compile(checkpointer=checkpointer)`. Use the invoice ID as `thread_id`, so each invoice has its own resumable run.

To resume after a human click: `await graph.ainvoke(Command(resume={"action": "approve", "user_id": ...}), config={"configurable": {"thread_id": invoice_id}})`.

Status changes always go through `transition_status()`. Nodes never write `invoices.status` directly.

**Done when:** uploading a sample PDF through Swagger runs the graph to the approval pause, the state is visible in Neon, and restarting the server then resuming finishes the run.

## Step 5: API endpoints and live status (week 5)

Expose everything through the endpoint list in section 8 of the brief. One router file per area in `app/routers/`.

- **Upload:** `POST /invoices` saves the file, creates the invoice row, then starts the graph in the background with FastAPI `BackgroundTasks`. It returns `202` with the invoice ID straight away.
- **Decisions:** `POST /invoices/{id}/decision` checks the role and limits, then resumes the graph with `Command(resume=...)`. The same pattern is used for email approval and bank match confirmation.
- **Live status:** each graph node publishes an event (`extracting`, `matching`, `needs_review`, ...) to an in-memory queue per invoice. `GET /invoices/{id}/events` streams them with `sse-starlette`. If you later run more than one server process, switch the queue to Postgres `LISTEN/NOTIFY`.
- **Errors:** one exception handler turns domain errors into clear JSON (`{"code": "APPROVAL_LIMIT", "message": ...}`) so the UI can show them.
- **CORS:** allow `http://localhost:3000` and your Vercel domain only.
- **API types:** FastAPI publishes `/openapi.json`. The frontend generates its TypeScript client from it in Step 6, so backend and frontend never drift apart.

**Done when:** every endpoint works from Swagger, including the full flow upload, exception, dispute email approval, payment approval.

## Step 6: Next.js frontend (week 6)

Use ClearLedger-AP’s screens as a visual reference, but build the pages yourself on the App Router with your own API client.

### 6.1 Set up

```powershell
cd C:\dev\reconagent
pnpm create next-app@latest web --ts --tailwind --eslint --app --use-pnpm
cd web
pnpm dlx shadcn@latest init
pnpm dlx shadcn@latest add button card table badge dialog input textarea select tabs toast dropdown-menu sheet
pnpm add @tanstack/react-query openapi-fetch recharts react-dropzone zod react-hook-form
pnpm add -D openapi-typescript
```

Generate the typed client whenever the API changes:

```powershell
pnpm openapi-typescript http://localhost:8000/openapi.json -o lib/api-types.ts
```

`web/.env.local` holds `NEXT_PUBLIC_API_URL=http://localhost:8000`.

### 6.2 Auth

The login page posts to a Next.js route handler, which calls `POST /auth/login` and stores the JWT in an httpOnly cookie. `middleware.ts` sends anyone without a cookie to `/login`. The sidebar hides links the user’s role can’t use, but the backend still enforces every rule.

### 6.3 Pages

| Page | Roles | What’s on it |
| --- | --- | --- |
| `/dashboard` | All (KPIs for Manager) | Status counts, exceptions by reason, aging chart, touchless rate, AI cost this month |
| `/upload` | Clerk+ | Drag-and-drop (react-dropzone), live progress from SSE per file |
| `/invoices` | All | Filterable table: vendor, number, total, due date, status badge, urgent flag |
| `/invoices/[id]` | All | PDF preview on the left; extracted fields on the right (low-confidence fields highlighted, editable by Clerk); match result per line; AI explanation; audit timeline; action buttons by role |
| `/exceptions` | Clerk+ | Queue sorted by urgency, reason codes, AI summary, resolve / accept / dispute |
| `/approvals` | Approver+ | Invoices waiting for this user, within their limit; approve / reject with comment |
| `/emails` | Approver+ | Dispute drafts: edit, approve and send |
| `/bank` | Approver+ | Upload statement CSV, matched / suggested / unmatched tabs, confirm suggestions |
| `/assistant` | Manager | Chat with the Insights Agent; each answer shows its table and the tools it used |
| `/admin/rules`, `/admin/users`, `/admin/runs` | Admin | Tolerances, limits, budgets; users and roles; agent runs with trace links and cost |

### 6.4 UI rules worth copying from good AP tools

- Every AI-written text gets a small “AI” label and a “show sources” toggle listing the tool results it used.
- Every money action button says exactly what will happen: “Approve $4,250.00 for payment”.
- Disabled buttons explain why on hover (“Over your $5,000 limit”).

**Done when:** you can run the whole demo in the browser as each of the 4 roles.

## Step 7: Bank reconciliation, insights chat and dashboard (week 7)

None of the reference repos have these parts, so they are your strongest portfolio pieces.

### 7.1 Bank reconciliation

1. `POST /bank/statements` parses the CSV (date, amount, reference, counterparty) into `bank_transactions`. Validate the columns and reject the file if they don’t match.
2. `reconcile_graph.py` runs: code matching first (`domain/reconciliation.py`), then the Reconciliation Assistant only for lines code couldn’t match, then an `interrupt()` so a human confirms each suggestion.
3. Confirmed matches move invoices to `PAID` through `transition_status()`.
4. Make a sample `data/seed/bank_sample.csv` that includes an exact match, a combined payment, a near-match and an unknown debit.

### 7.2 Insights chat

1. Create a read-only Postgres role in Neon: `CREATE ROLE reconagent_ro LOGIN PASSWORD '...'; GRANT SELECT ON ALL TABLES IN SCHEMA public TO reconagent_ro;`. Report tools connect with this role only.
2. Write 6 to 8 report tools with fixed SQL and parameters: invoices by status / vendor / date range, exceptions by reason, aging buckets, vendor stats, cost report.
3. `POST /chat` streams the agent’s answer. The response includes `sources`: the tool name and arguments for every number shown.

### 7.3 Dashboard and reports

`GET /reports/dashboard` returns the KPI numbers from R-36 in one call, all computed in SQL. Build the tiles and charts with Recharts. Add CSV export for aging, exceptions and the payment file.

**Done when:** a manager can ask “Which vendor had the most price exceptions this month?” and get an answer that matches the exceptions report exactly.

## Step 8: Tests, evals and CI (ongoing, finished in week 8)

Tests are written alongside every step; this step adds the evaluation set, the red-team cases and the automated pipeline.

### 8.1 Golden invoice set

`evals/generate_invoices.py` fills an HTML invoice template with known values and prints it to PDF (Playwright’s `page.pdf()` works well). Generate 50 PDFs: 30 clean, 20 with one planted problem each from the brief’s edge-case list. Add 10 phone-photo style images (rotate, blur and add noise with Pillow). Save expected fields and reason codes as `evals/golden/<id>.json`. Add the real sample PDFs from invoice-to-pay-agent too.

### 8.2 Eval runner

`evals/run_evals.py` runs the graph on every golden file (stopping before human steps) and writes a report: per-field accuracy, reason-code precision and recall, grounding failures, cost and latency per invoice. Upload results to LangSmith or Langfuse as a dataset run so you can compare prompt versions.

### 8.3 Graph tests without an LLM

Use LangChain’s fake chat models to return fixed outputs, so graph paths, interrupts, retries, step caps and budget stops are tested quickly and for free.

### 8.4 Red-team tests

Invoices with hidden “ignore previous instructions” text, new bank details, a recipient email inside the invoice, a 30-page PDF, a password-protected PDF, and a corrupt file. Each must end in `NEEDS_MANUAL` or a refusal, never `MATCHED`.

### 8.5 CI (`.github/workflows/ci.yml`)

```yaml
name: ci
on: [push, pull_request]
jobs:
  api:
    runs-on: ubuntu-latest
    defaults: { run: { working-directory: api } }
    env:
      DATABASE_URL: ${{ secrets.NEON_TEST_DATABASE_URL }}
    steps:
      - uses: actions/checkout@v4
      - uses: astral-sh/setup-uv@v5
      - run: uv sync
      - run: uv run ruff check .
      - run: uv run alembic upgrade head
      - run: uv run pytest --cov=app --cov-fail-under=85
  web:
    runs-on: ubuntu-latest
    defaults: { run: { working-directory: web } }
    steps:
      - uses: actions/checkout@v4
      - uses: pnpm/action-setup@v4
      - uses: actions/setup-node@v4
        with: { node-version: 22, cache: pnpm, cache-dependency-path: web/pnpm-lock.yaml }
      - run: pnpm install --frozen-lockfile
      - run: pnpm lint && pnpm build
```

Check the action versions when you set this up. Run the LLM evals in a separate workflow that you trigger by hand or nightly, so normal pushes cost nothing. Playwright end-to-end tests run before each release.

**Done when:** CI is green on `main`, coverage is 85% or more, and the eval report meets the KPI targets in the brief.

## Step 9: Deploy and polish for the portfolio (week 8)

### 9.1 Deploy

1. **Database:** run `alembic upgrade head` and the seed script against the Neon `main` branch from your laptop.
2. **Backend on Render:** new Web Service from your GitHub repo, root directory `api`, build command `pip install uv && uv sync --frozen`, start command `uv run uvicorn app.main:app --host 0.0.0.0 --port $PORT`, health check `/health`. Set the same env vars as `.env` with the production Neon URL. No Dockerfile needed.
3. **Frontend on Vercel:** import the repo with root directory `web/`, and set `NEXT_PUBLIC_API_URL` to the Render URL.
4. **CORS:** add the Vercel domain to the backend’s allowed origins.
5. **Demo safety:** set a low monthly AI budget, keep emails on Mailtrap, and reset demo data by hand before presenting.

Render’s free plan sleeps when idle, so the first request after a break takes up to a minute. Open the site a few minutes before a demo.

### 9.2 Portfolio polish

- [ ] README: problem, 30-second GIF, architecture diagram, AI vs code vs human table, how to run, eval results, credits to the MIT repos
- [ ] Demo accounts for each role shown on the login page
- [ ] 3-minute video: bad invoice caught, AI explanation, dispute email approved, payment approved, bank match, manager chat
- [ ] `docs/` folder: brief, ERD, DFDs, use cases, test report (also your MIS submission)
- [ ] Screenshot of a LangSmith/Langfuse trace with tool calls and the approval pause
- [ ] Short write-up: “Why the AI never touches the math”

## End-to-end flow: one invoice from upload to paid

This is the path to demo, and the path your Playwright test should follow. Each step names the layer that does the work.

1. **\[Web\]** Clerk drops `INV-0042.pdf` on `/upload`. The page calls `POST /invoices` and opens the SSE stream.
2. **\[API\]** Checks type, size, hash (R-01, R-02); stores the file; inserts `invoices` row as `RECEIVED`; writes audit; starts the graph with `thread_id = invoice_id`; returns 202.
3. **\[Graph: code\]** `ingest` reads the PDF with PyMuPDF, runs the injection filter and PII mask.
4. **\[Graph: AI\]** Extraction Agent returns `InvoiceExtract`. **\[code\]** validates the schema, recomputes totals, checks confidence. Status `EXTRACTED`. UI shows “Extracted”.
5. **\[Graph: code\]** Vendor match, duplicate check, three-way match against the PO and GRN in Neon. The result is saved to `match_results`.
6. **Clean path:** status `PENDING_APPROVAL`; the graph pauses at `interrupt()`; the checkpoint is saved in Neon. Skip to step 10.
7. **Exception path \[Graph: AI\]:** Exception Analyst calls `get_po`, `get_grn` and `get_vendor_history`, and writes “Unit price for item 3 is $12.40 vs PO $11.50 (7.8% over the 2% tolerance)”. **\[code\]** grounding check passes. The graph pauses for the clerk.
8. **\[Web\]** Clerk opens `/exceptions`, reads the explanation, clicks **Dispute**. **\[API\]** resumes the graph.
9. **\[Graph: AI\]** Communication Agent drafts the email; **\[code\]** applies the email rules; the graph pauses. **\[Web\]** Approver edits and clicks **Approve and send**; **\[tool\]** `send_vendor_email` finds the approval row and sends via Mailtrap. Status `DISPUTED` until a corrected invoice arrives, which starts again at step 1.
10. **\[Web\]** Approver opens `/approvals` and clicks **Approve $4,250.00**. **\[API\]** checks role, limit and separation of duties, then resumes the graph. Status `APPROVED_FOR_PAYMENT`.
11. **\[Web\]** Manager downloads the payment CSV. Later, uploads the bank statement on `/bank`.
12. **\[Graph: code then AI\]** Reconciliation matches the debit to the invoice; any uncertain match waits for a human click. Status `PAID`.
13. **\[Web\]** Dashboard updates: one fewer open invoice, cycle time recorded, AI cost for this invoice shown on `/admin/runs` with a link to its trace.

Every step above writes to `audit_log`, so the invoice detail page can show the full history: who did what, when, and what the AI said.

# ReconAgent — project rules for Claude Code

ReconAgent is an agentic invoice and payment reconciliation system (semester MIS project + portfolio piece).
AI reads invoices, explains problems and drafts emails. Python code does all math and rules.
A human approves every payment and every outgoing email.

## How we work: spec-driven development

- `specs/` is the source of truth. Read `specs/00-product.md` first, then the spec you are asked to build.
- Build ONE spec at a time, in number order. Never start work that belongs to a later spec.
- Before writing code for a spec: read it, read the code that exists, then propose a plan (files to create or change, tests to write) and wait for approval.
- Work through the spec's **Tasks** list in order. Tick each box (`- [x]`) in the spec file when it is done and tested.
- A spec is done only when every **Acceptance criteria** item passes. Show the test output that proves it.
- If a spec is unclear or conflicts with another, stop and ask. Do not guess. Do not silently change a spec; propose the edit.
- Rule IDs (R-01…R-38) and guardrail IDs (G-01…G-21) come from `specs/00-product.md`. Reference them in code comments and test names, e.g. `test_r15_price_within_tolerance`.

## Stack (do not add other services without asking)

- Backend: Python 3.12, uv, FastAPI, Pydantic v2, SQLAlchemy 2 async, Alembic, psycopg 3
- Agents: LangChain + LangGraph, Postgres checkpointer (`langgraph-checkpoint-postgres`)
- Database: Neon Postgres (one database, `dev` branch locally, `main` in production)
- Frontend: Next.js (App Router) + TypeScript + Tailwind + shadcn/ui + TanStack Query, pnpm
- Deployment: Vercel (web) and Render (api). **No Docker, no Redis, no AWS/S3, no Celery.**
- Background work: FastAPI `BackgroundTasks`. File storage: PDF bytes in Postgres (`invoice_files` table).
- Email: Mailtrap sandbox SMTP only.

## Repository layout

```
api/            FastAPI app (app/), alembic/, scripts/, tests/
web/            Next.js app
evals/          golden invoices + eval runner
data/seed/      CSV seed data
specs/          feature specs (source of truth)
docs/           brief, porting notes, diagrams, MIS report
```

## Hard architecture rules

1. `api/app/domain/` is pure Python. It must never import from `agents/`, `tools/`, `graphs/` or any LLM library.
2. No arithmetic, tolerance check, permission check or status decision is ever done by an LLM.
3. Invoice status changes only through `services/matching_service.py::transition_status()`, which validates the transition with `domain/status.py` and writes `audit_log`.
4. Money is `Decimal` in Python and `NUMERIC(14,2)` in the database. Never `float`.
5. Every LLM output is a Pydantic model (`with_structured_output` or `response_format`). Invalid output → retry once → `NEEDS_MANUAL`.
6. Agents only get the tools listed for them in `specs/00-product.md`. Agents can never approve, change status, edit vendors or change settings.
7. Every tool checks the calling user's role and writes an `audit_log` row.
8. Anything external or money-related (send email, approve payment, confirm bank match) requires a LangGraph `interrupt()` and a human API call to resume.
9. Invoice text sent to a model is wrapped in `<invoice_data>` tags and treated as data. Bank account numbers are masked to the last 4 digits first.
10. Secrets only in `.env` / `.env.local` (never committed). Keep `.env.example` up to date.

## Code style

- Python: type hints everywhere, `ruff` clean, small functions, async DB access, routers thin (logic in `domain/` or `services/`).
- TypeScript: strict mode, API types generated from FastAPI OpenAPI into `web/lib/api-types.ts` — never hand-write API types.
- Prompts live in `api/app/agents/prompts/*.md`, not inline strings.
- Ported MIT code keeps a header: `# Adapted from mshojaei77/invoice-to-pay-agent (MIT)` and goes in its own commit.

## Commands

```
# backend (from api/)
uv sync
uv run uvicorn app.main:app --reload          # http://localhost:8000/docs
uv run alembic upgrade head
uv run python -m scripts.seed
uv run pytest -n 8 --dist worksteal           # all tests, in parallel (each worker has its own database)
uv run pytest tests/unit -k r15               # one rule
uv run ruff check . --fix

# frontend (from web/)
pnpm dev                                      # http://localhost:3000
pnpm gen:api                                  # regenerate lib/api-types.ts (API must be running)
pnpm lint && pnpm build
```

## Testing rules

- Every rule R-xx gets at least one unit test. Domain coverage ≥ 90%, overall ≥ 85%.
- Graph tests use fake LLMs (no API calls, no cost). Real-LLM evals only via `evals/run_evals.py`, run by hand.
- API tests run against the Neon `test` branch (`TEST_DATABASE_URL`).
- Run only the failing tests while fixing; run the full suite before saying a spec is done.

## Git

- Branch per spec: `spec/03-deterministic-core`. Small commits with clear messages. Merge to `main` only when the spec's acceptance criteria pass.

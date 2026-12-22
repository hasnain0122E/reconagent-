# ReconAgent

Agentic invoice and payment reconciliation for a fictional distributor (BrightLine). AI reads invoices, explains problems and drafts emails; Python code does all math and rules; a human approves every payment and every outgoing email. See `specs/00-product.md`.

## How to run locally

Needs: uv, Node + pnpm, a Neon Postgres `dev` branch.

```
# backend
cd api
cp -n .env.example .env     # first time only (-n never overwrites); then fill in the values
uv sync
uv run alembic upgrade head              # create the tables
uv run python -m scripts.seed            # demo users, vendors, POs, GRNs (safe to repeat)
uv run uvicorn app.main:app --reload     # http://localhost:8000/docs
uv run pytest -n 8 --dist worksteal      # needs TEST_DATABASE_URL
uv run ruff check .

# frontend (second terminal)
cd web
cp -n .env.example .env.local
pnpm install
pnpm dev                                  # http://localhost:3000
pnpm gen:api                              # regenerate lib/api-types.ts (API must be running)
pnpm lint && pnpm build
```

On Windows keep `--reload`: without it uvicorn picks an event loop that psycopg cannot use.

## Demo accounts

Demo data only. All accounts use the password `Demo123!`.

| Email | Role |
|---|---|
| clerk@demo.local | clerk |
| approver@demo.local | approver (up to $5,000) |
| manager@demo.local | manager |
| admin@demo.local | admin |

## Databases

Use a Neon `dev` branch in `DATABASE_URL` (pooled) and `DATABASE_URL_DIRECT` (direct), and a `test`
branch in `TEST_DATABASE_URL`. Migrations and the seed refuse to run on the `production` branch
unless `ALLOW_PRODUCTION=1` is set for that command.

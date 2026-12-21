# ReconAgent

Agentic invoice and payment reconciliation for a fictional distributor (BrightLine). AI reads invoices, explains problems and drafts emails; Python code does all math and rules; a human approves every payment and every outgoing email. See `specs/00-product.md`.

## How to run locally

Needs: uv, Node + pnpm, a Neon Postgres `dev` branch.

```
# backend
cd api
cp .env.example .env        # fill in DATABASE_URL, JWT_SECRET, GROQ_API_KEY ...
uv sync
uv run uvicorn app.main:app --reload     # http://localhost:8000/docs
uv run pytest
uv run ruff check .

# frontend (second terminal)
cd web
cp .env.example .env.local
pnpm install
pnpm dev                                  # http://localhost:3000
pnpm gen:api                              # regenerate lib/api-types.ts (API must be running)
pnpm lint && pnpm build
```

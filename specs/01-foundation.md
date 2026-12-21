# 01 — Foundation: monorepo, backend and frontend skeletons, Neon

**Depends on:** nothing (you already created the project folder and git repo).
**Branch:** `spec/01-foundation`

## Goal

A running FastAPI app and a running Next.js app in one repo, connected to the Neon `dev` branch, with lint and tests wired up. No features yet.

## Requirements

1. Folder layout exactly as in `CLAUDE.md` (`api/`, `web/`, `evals/`, `data/seed/`, `specs/`, `docs/`).
2. `api/` is a uv project on Python 3.12 with these dependencies:
   - runtime: fastapi, uvicorn[standard], pydantic, pydantic-settings, sqlalchemy[asyncio], psycopg[binary,pool], alembic, python-multipart, pyjwt, pwdlib[argon2], rapidfuzz, pymupdf, sse-starlette, httpx, langchain, langchain-core, langgraph, langgraph-checkpoint-postgres, langsmith, and ONE provider package (langchain-openai / langchain-anthropic / langchain-google-genai / langchain-groq)
   - dev: pytest, pytest-asyncio, pytest-cov, hypothesis, ruff
3. `api/app/config.py`: `Settings` (pydantic-settings) reading `api/.env`: `DATABASE_URL`, `DATABASE_URL_DIRECT`, `TEST_DATABASE_URL`, `JWT_SECRET`, `JWT_EXPIRE_MINUTES=480`, `CORS_ORIGINS`, `LLM_PROVIDER`, `LLM_MODEL_MAIN`, `LLM_MODEL_SMALL`, provider API key, `LANGSMITH_API_KEY`, `LANGSMITH_TRACING`, `MONTHLY_AI_BUDGET_USD=20`, `SMTP_HOST/PORT/USER/PASSWORD` (Mailtrap).
4. `api/app/db.py`: one async engine (psycopg 3, pool_pre_ping=True) + `get_session` dependency.
5. `api/app/main.py`: app with CORS from settings and `GET /health` returning `{"status": "ok", "db": true|false}` (runs `SELECT 1`).
6. `web/`: Next.js App Router, TypeScript strict, Tailwind, ESLint, pnpm, shadcn/ui initialised. Home page calls `GET /health` and shows the result.
7. `web/package.json` script `gen:api` = `openapi-typescript http://localhost:8000/openapi.json -o lib/api-types.ts`.
8. Root files: `.gitignore` (.env, .env.local, .venv, __pycache__, node_modules, .next, .pytest_cache, coverage), `README.md` (one paragraph + how to run), `LICENSE` (MIT), `THIRD_PARTY_NOTICES.md`, `api/.env.example`, `web/.env.example`.
9. `.github/workflows/ci.yml`: job `api` (uv sync, ruff, pytest) and job `web` (pnpm install, lint, build). No Docker.

## Acceptance criteria

- [ ] `uv run uvicorn app.main:app --reload` starts; `http://localhost:8000/health` returns `{"status":"ok","db":true}` against Neon dev.
- [ ] `pnpm dev` starts; `http://localhost:3000` shows "API: ok, DB: ok".
- [x] `uv run pytest` passes (at least a test for `/health` using httpx `AsyncClient`).
- [x] `uv run ruff check .`, `pnpm lint` and `pnpm build` pass.
- [ ] No secrets in git (`git grep -i "api_key="` finds only `.env.example` placeholders).

## Tasks

- [x] Create folders and root files
- [x] `uv init --app --python 3.12` in `api/`, add dependencies
- [x] config.py, db.py, main.py with /health
- [x] test for /health
- [x] `pnpm create next-app@latest web --ts --tailwind --eslint --app --use-pnpm`; `pnpm dlx shadcn@latest init`
- [x] Add TanStack Query provider, `lib/api.ts` (openapi-fetch client), home page health check
- [x] gen:api script, `.env.example` files
- [x] CI workflow
- [x] Update README "How to run locally"

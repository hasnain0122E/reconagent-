# 10 — Simple deployment: Render (API) + Vercel (web) + Neon

**Depends on:** 09 (or 08 if short on time). **Branch:** `spec/10-deploy`

## Goal

A public demo link that anyone can log into with demo accounts. No Docker, no AWS, no Redis.

## Requirements

### Neon
- Use the `main` branch for production. Run `alembic upgrade head` and the seed scripts against it from your laptop (set `DATABASE_URL_DIRECT` to the main branch temporarily).
- Create the `reconagent_ro` role on `main` too.

### Render (backend, Web Service, free or starter plan)
- Connect the GitHub repo; **Root Directory** `api`.
- Runtime Python; set env var `PYTHON_VERSION=3.12.x` (or add `api/.python-version`).
- Build command: `pip install uv && uv sync --frozen`
- Start command: `uv run uvicorn app.main:app --host 0.0.0.0 --port $PORT`
- Env vars: everything in `api/.env.example` with production values; `CORS_ORIGINS=https://<your-app>.vercel.app`.
- Health check path `/health`.
- Note: the free plan sleeps after inactivity (first request is slow) and runs one instance — fine for the in-process SSE queue and BackgroundTasks. Files are in Postgres, so nothing is lost on restart.
- Check current Render docs for exact field names when setting up.

### Vercel (frontend)
- Import repo; **Root Directory** `web`; framework Next.js; package manager pnpm.
- Env: `NEXT_PUBLIC_API_URL=https://<your-api>.onrender.com` (and any server-side API URL used by the proxy route).
- Cookies: since the proxy route runs on Vercel, the auth cookie stays first-party on the Vercel domain.

### Demo safety
- `MONTHLY_AI_BUDGET_USD` low (e.g. 5) in production.
- SMTP = Mailtrap sandbox only.
- Admin endpoint or script `scripts/reset_demo.py` to wipe invoices/bank data and re-seed; run it by hand before presenting.
- Login page shows demo credentials and a banner "Demo data only".

### README final
- Problem, screenshot/GIF, architecture diagram, "AI vs code vs human" table, live demo link + accounts, local setup, eval results, credits (MIT repos).

## Acceptance criteria

- [ ] Live URL: login as each role works; upload → extraction → approval works end to end in production.
- [ ] `/health` on Render returns db true.
- [ ] No secrets in the repo; production budget set.
- [ ] README complete with live link.

## Tasks

- [ ] Neon main: migrate + seed
- [ ] Render service + env vars
- [ ] Vercel project + env vars
- [ ] reset_demo script
- [ ] README + demo video

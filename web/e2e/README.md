# End-to-end tests

They drive a real browser against the running app, so start both first:

```
cd api && uv run uvicorn app.main:app --port 8000
cd web && pnpm dev
```

Then, from `web/`:

```
pnpm exec playwright install chromium   # once
pnpm test:e2e                           # smoke test: login, upload, view invoice
```

The full demo uses real AI models (a few cents) and two fresh invoices:

```
cd api && uv run python -m scripts.make_demo_invoices ../web/e2e/.demo
cd ../web && E2E_DEMO_DIR=e2e/.demo pnpm test:e2e demo
```

The bank reconciliation test (spec 07) imports `data/seed/bank_sample.csv`. It changes data, so
reset the demo invoices it matches first:

```
cd api && uv run python -m scripts.seed_demo_invoices --reset
cd ../web && E2E_BANK=1 pnpm test:e2e bank
```

`E2E_DEMO_UPLOADED=1` continues a demo whose two invoices were already uploaded.
`E2E_CHANNEL=chrome` uses an installed Google Chrome instead of downloading Playwright's Chromium.
`E2E_BASE_URL` (default `http://localhost:3000`) and `E2E_PASSWORD` (default: the demo password
from the README) can be changed with environment variables.

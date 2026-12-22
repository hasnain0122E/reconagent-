# 06 — Frontend: login, upload, invoices, exceptions, approvals, emails

**Depends on:** 05. **Branch:** `spec/06-frontend-core`

## Goal

The whole invoice workflow can be done in the browser by each role. Visual reference: ClearLedger-AP screens (look only, don't copy code).

## Requirements

### Setup
- shadcn components: button card table badge dialog input textarea select tabs sonner dropdown-menu sheet skeleton tooltip.
- Packages: @tanstack/react-query, openapi-fetch, openapi-typescript (dev), react-dropzone, react-hook-form, zod, recharts, lucide-react.
- `lib/api.ts`: openapi-fetch client typed by `lib/api-types.ts`, base URL from `NEXT_PUBLIC_API_URL`, adds `Authorization` header.

### Auth
- `/login` page → Next route handler `app/api/login/route.ts` calls `POST /auth/login`, stores JWT in an httpOnly cookie, returns the user.
- Server components / route handlers read the cookie; client calls go through a small proxy route `app/api/proxy/[...path]/route.ts` that attaches the token (keeps the token out of JS).
- `middleware.ts` redirects to `/login` when no cookie.
- Sidebar shows only links allowed for the role; login page lists the 4 demo accounts.

### Pages (all under `app/(app)/`)
| Route | Contents |
|---|---|
| `/upload` | dropzone (PDF/PNG/JPG), per-file progress from SSE (`EventSource` via proxy), link to invoice when done |
| `/invoices` | table: vendor, invoice no., date, due, total, status badge, urgent icon; filters; pagination |
| `/invoices/[id]` | left: file preview (`<iframe>` for PDF / `<img>`); right tabs: **Fields** (editable by clerk, low-confidence in amber), **Matching** (per-line PO vs invoice vs received, failed cells red), **AI explanation** (with "AI" badge + "show sources" listing tool results), **Emails**, **Audit trail** (timeline); action bar depends on `pending_action` and role |
| `/exceptions` | queue sorted by urgency; reason chips; AI summary; buttons Fix / Accept (reason dialog) / Dispute / Reject |
| `/approvals` | invoices waiting for the current user within their limit; approve/reject with comment; button text shows exact amount ("Approve $4,250.00") |
| `/emails` | drafts list → editor → "Approve and send" (approver+) |
| `/admin/rules` | form for settings (admin) |
| `/admin/users` | list + create user + change role (admin) — add `GET/POST/PATCH /users` to API in this spec |

### UX rules
- Disabled buttons show a tooltip with the reason (e.g. "Over your $5,000 limit", "You uploaded this invoice").
- API errors (`{code, message}`) appear as toasts.
- Loading skeletons, empty states, and status badge colours consistent across pages.
- Money formatted with `Intl.NumberFormat` using the invoice currency.

### Decisions made while building
- Next.js 16 renamed `middleware.ts` to `proxy.ts`; the redirect to `/login` lives there. `/api/*` is left out of it, so large uploads stream straight to the route handler.
- `lib/api.ts` is the browser client: it calls `/api/proxy`, so the token stays in the httpOnly cookie. Server code (`lib/session.ts`) uses a plain `fetch`: openapi-fetch makes a random request id, which Next 16 forbids while prerendering.
- Errors are `{code, message, detail}`: `detail` stays so older clients and tests keep working.
- Buttons are not decided in the browser. The invoice detail and the exception queue carry `actions` (`{action, allowed, reason}`) computed by the same checks the API enforces; `/approvals` carries `allowed` and `reason` per invoice. A disabled button shows that reason.
- Added API routes: `GET /exceptions/queue` (urgent first, then due date), `GET /approvals`, `GET/POST/PATCH /users` (admin), `POST/PATCH /vendors` (manager; a new `bank_last4` holds payments for 48 hours, SD-3).
- `/admin/vendors` (manager) was added to the pages.
- With `cacheComponents` on, every page renders a static shell; the session, `params` and `searchParams` are read inside `<Suspense>`.
- The file preview is an `<iframe>` for PDFs and images alike.
- The live event stream ends at once when the invoice has already settled, so the upload page never waits for nothing. It also ends its database transaction before streaming.
- Server-side GETs to the API are tried once more if the connection drops (uvicorn closes idle keep-alive connections after 5 seconds).
- The Playwright tests run against a running app (`web/e2e/README.md`): a smoke test (login, upload, view invoice, a link check per role) and the full demo with real models, which uses fresh invoices from `scripts/make_demo_invoices.py`. `E2E_CHANNEL=chrome` uses an installed Chrome.

## Acceptance criteria

- [x] Full demo in browser: clerk uploads clean + bad invoice → bad one appears in exceptions with AI explanation → clerk disputes → approver sends email → approver approves clean invoice → manager downloads payment CSV.
- [x] Role-hidden links and disabled buttons match backend rules (backend still enforces).
- [x] `pnpm lint` and `pnpm build` pass; no `any` in `lib/`.
- [x] Playwright smoke test for login + upload + view invoice (`web/e2e/`).

## Tasks

- [x] packages, api client, gen:api
- [x] auth cookie flow, proxy route, middleware, layout + sidebar
- [x] upload page with SSE
- [x] invoices list + detail (tabs)
- [x] exceptions, approvals, emails pages
- [x] admin rules + users (+ API routes)
- [x] Playwright smoke test

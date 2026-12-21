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

## Acceptance criteria

- [ ] Full demo in browser: clerk uploads clean + bad invoice → bad one appears in exceptions with AI explanation → clerk disputes → approver sends email → approver approves clean invoice → manager downloads payment CSV.
- [ ] Role-hidden links and disabled buttons match backend rules (backend still enforces).
- [ ] `pnpm lint` and `pnpm build` pass; no `any` in `lib/`.
- [ ] Playwright smoke test for login + upload + view invoice (`web/e2e/`).

## Tasks

- [ ] packages, api client, gen:api
- [ ] auth cookie flow, proxy route, middleware, layout + sidebar
- [ ] upload page with SSE
- [ ] invoices list + detail (tabs)
- [ ] exceptions, approvals, emails pages
- [ ] admin rules + users (+ API routes)
- [ ] Playwright smoke test

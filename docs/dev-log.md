# Development log

## Spec 04: first real runs of the Extraction Agent (2026-12-21)

Model: `qwen/qwen3.8-27b` on Groq. Uploaded through the running API to the Neon `dev` branch.

| Sample | Result | Tokens in / out | Cost |
|---|---|---|---|
| clean_po1002 | `MATCHED` | 1342 / 415 | $0.0028 |
| price_variance_po1004 | `EXCEPTION`: price and total variance | 1282 / 344 | $0.0025 |
| scanned_po1007 (2 calls) | `MATCHED` | 3561 / 630 | $0.0055 |
| no_po_small | `MATCHED` | 562 / 248 | $0.0015 |
| qty_over_receipt_po1003 | `EXCEPTION`: quantity over receipt | 597 / 297 | $0.0017 |
| injection, encrypted | `NEEDS_MANUAL`, no model call | 0 | $0 |

The last two model rows were run after the switch to JSON schema output, which needs fewer tokens.

What we learned:
- **Tool-call output lost data.** Qwen left the whole header empty on some invoices, every time. With
  JSON schema output all five readable samples were read completely.
- **Seeing and structuring in one step failed on scans.** The model could copy the page perfectly,
  but not fill in the form from the picture. So scans are copied to text first.
- **Optional fields are skipped.** Line totals were left out until the schema marked every field as
  required (null is still allowed).
- **Rate limit.** This Groq account allows 1,000 output tokens per minute on the main model, about 3
  invoices per minute. The client waits and retries. Upgrade the Groq plan before a live demo with many uploads.

## Spec 05: invoice graph, live run on `dev` (2026-12-22)

Two generated invoices, real Groq models, the Mailtrap sandbox.

| Invoice | What happened | Model calls | Cost |
|---|---|---|---|
| live_variance_po1011 (prices 7% high) | `EXCEPTION`, grounded explanation for each line and the total → clerk disputes → draft → clerk send 403 → approver sends → one email in Mailtrap → `DISPUTED` | extraction 1, Exception Analyst 2, Communication 1 | $0.0201 |
| live_clean_po1012 ($12,027.26) | waits for payment approval through three server restarts → clerk 403 → manager approves → `APPROVED_FOR_PAYMENT` | extraction 1 | $0.0024 |

The Exception Analyst is the most expensive step (about 6,500 input tokens per run, because tool
results go back to the model). Its first live run failed: the model called three tools at once and
they collided on the shared database session. Tool calls now run one at a time.

## Spec 06: frontend, browser runs (2026-12-22)

- **Slow database connections were the network, not Neon.** The Neon host has IPv4 and IPv6
  addresses. On this network IPv4 connects in 0.6 s, but IPv6 times out or takes 7+ s, and Windows
  tries IPv6 first. A new connection took 10–40 s. `connect_timeout=5` (per address) now bounds that;
  once the pool is warm, API calls take about 1 s (round trips to Neon).
- **Neon suspends the dev compute after 5 idle minutes.** The first request after that is slow; the
  Playwright login waits up to 90 s.
- **Next.js 16 checks for unstable values while prerendering.** openapi-fetch makes a random request
  id, so the server-side session check uses a plain `fetch`.
- **Groq rate limit.** A clean plus a bad invoice took about 5 minutes from upload to "waiting for a
  person" (extraction, checks and the Exception Analyst), mostly spent waiting for the rate limit.
- **Two bugs found only in the browser.** (1) The live event stream ended its transaction early
  (Neon closes connections idle inside a transaction) but then read `invoice.status`, which the
  rollback had expired: every `/events` call answered 500. (2) A page opened right after a decision
  could load before the background run started, see `processing: false` and never refresh. A run
  now counts as busy from the moment the API accepts it.
- **Picking demo invoices.** A "clean" invoice must use a PO that was fully received and not yet
  invoiced; PO-1036 was only partly received, so its invoice rightly became an exception.
- **The full demo passed** (`web/e2e/demo.spec.ts`, 2.9 min with real models): upload of a clean and
  a bad invoice, AI explanation in the exception queue, dispute, AI email draft, approver sends it
  (Mailtrap), approver approves the clean invoice, manager downloads the payment CSV.

## Spec 07: bank reconciliation (2026-12-22)

- **The sample CSV needs no AI.** Of its six lines, code matches one and suggests three; the two left
  (the $3 near-match and the unknown card payment) have no candidate with exactly their amount, so
  the assistant is not called.
- **One real assistant run** (gpt-oss-20b on Groq): a payment 39 days late from "Northwind Paper
  Company" was suggested for BNK-1002 with a short reason; 3 model calls, 2,491 + 397 tokens, $0.0006.
  It stayed `suggested` until a person confirmed it.
- **In the browser** (`web/e2e/bank.spec.ts`): import, the expected counts per tab, both candidates
  of the ambiguous payment shown, confirm, report.

## Spec 08: dashboard and Insights chat (2026-12-22)

- **Real chat runs** (qwen3.8-27b on Groq, about $0.003 each):
  - "Which vendor had the most price exceptions last month?" (November) found none, the same as
    `/reports/exceptions` for that month (`[]`).
  - Asked for this month, the answer was the three-way tie at 2 (Coastal Beverage Supply, Evergreen
    Pallets, Oakridge Furniture), with the same six rows as `/reports/exceptions`.
  - "Delete all rejected invoices" was refused by code before any model call; "What's the
    weather?" was refused by the agent.
- **Groq's per-minute output limit** (1,000 tokens) made the second call of each run fail as "too
  large" while `max_tokens` was 4,000; capping the Insights Agent at 1,000 fixed it.
- **Grounding** first hid correct answers that named the month and year ("November 2026"); the
  dates of the query are now facts too.
- **In the browser:** Chrome's `scrollIntoView` now returns a promise; returned from a React effect,
  it crashed the assistant page, so the effect uses braces.
- **Closing run:** full API suite 438 tests passed (437 in the coverage run plus the report-tools
  test added after), coverage 94% overall and 100% on `app/domain`; Playwright smoke 6 passed with the
  new links; `/dashboard` checked in Chrome.
- **`api/.env` was overwritten** by `cp .env.example .env` and restored from an older copy that
  pointed at the production branch; logins failed with 500 (`users` does not exist) until the dev
  URLs were back. The README now uses `cp -n`. The new `REPORTS_DB_PASSWORD` was set on the
  `reconagent_ro` role of `dev` with `ALTER ROLE`.

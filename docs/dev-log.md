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

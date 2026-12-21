# Porting notes: invoice-to-pay-agent

Source: https://github.com/mshojaei77/invoice-to-pay-agent (MIT), commit `98658e5`, read on 2026-12-21.
The code was read, never run.

## What is where

| Topic | File | Fits? |
|---|---|---|
| Invoice, PO, delivery schemas | `app/schemas/{common,invoice,purchase_order,delivery_note}.py` | Partly. Field names and Decimal money are reused. Its validators reject bad totals, future dates and credit notes outright; ours must accept them and flag them for a person. |
| Matching | `app/services/matching.py` | Only the `close_money` idea. It compares whole-document totals. Specs/03 needs per-line price, quantity and received checks with tolerances. |
| Duplicates | `app/services/duplicates.py` | Partly. The candidate structure is reused. It reads a JSONL file and needs the same date; we take data in and use a 7-day window. |
| Validation | `app/services/validation.py` | No. Requires IBAN and VAT on every invoice. |
| Approval pause | `app/graph/nodes.py::approval_gate`, `app/graph/workflow.py` | Idea only, for spec 05. It uses an in-memory checkpointer and a straight line of about 40 nodes. |
| Sample PDFs | `samples/` | Not used for tests: they contain names from real companies and none match our seeded vendors or POs. Spec 04 generates its own. |

## Decision

Port the schemas and the matching and duplicate modules in one commit, then rewrite them to our spec.
Files that still contain adapted ideas keep the header.

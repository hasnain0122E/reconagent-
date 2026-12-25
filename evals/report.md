# ReconAgent Evaluation Report

- **Generated:** 2026-12-25T19:11:36.734888+00:00
- **Models:** main=`qwen/qwen3.8-27b`, small=`openai/gpt-oss-20b`
- **Cases evaluated:** 18
- **Total AI cost:** `$0.0947` (avg `$0.0053` / invoice)
- **Latency:** avg `33.04s`, p95 `86.42s`

## Project KPIs (`specs/00-product.md`)

| KPI | Target | Measured | Verdict |
|---|---|---|---|
| Extraction field accuracy | ≥ 95% | 98.3% | **PASS** |
| Touchless rate (clean invoices) | ≥ 70% | 100.0% | **PASS** |
| Planted duplicates caught | 100% | 100.0% (2 tested) | **PASS** |
| Bad invoices marked MATCHED | 0 | 0 | **PASS** |
| Average AI cost / invoice | < $0.05 | $0.0053 | **PASS** |
| Invoices with full audit trail | 100% | 100.0% | **PASS** |

## Classification & Grounding Metrics

| Metric | Value |
|---|---|
| Status accuracy | 100.0% |
| Reason-code precision | 100.0% |
| Reason-code recall | 100.0% |
| Reason-code F1 | 100.0% |
| Grounding failures | 0 / 14 explanations |

## Per-Field Extraction Accuracy

| Field | Accuracy |
|---|---|
| `vendor_name` | 88.9% |
| `vendor_tax_id` | 100.0% |
| `invoice_number` | 94.4% |
| `po_number` | 100.0% |
| `invoice_date` | 100.0% |
| `due_date` | 100.0% |
| `currency` | 100.0% |
| `subtotal` | 100.0% |
| `tax` | 100.0% |
| `total` | 100.0% |

## Breakdown by Category

| Category | Count | Field accuracy | Status accuracy |
|---|---|---|---|
| clean | 5 | 100.0% | 100.0% |
| problem | 11 | 98.2% | 100.0% |
| photo | 2 | 95.0% | 100.0% |

## Cases with Gaps (3)

| Case | Expected status | Actual status | Expected codes | Actual codes | Field misses |
|---|---|---|---|---|---|
| `photo_08` | `EXCEPTION` | `EXCEPTION` | PRICE_VARIANCE, TOTAL_VARIANCE | PRICE_VARIANCE, TOTAL_VARIANCE | invoice_number |
| `problem_02_qty_over_receipt` | `EXCEPTION` | `EXCEPTION` | QTY_EXCEEDS_RECEIPT | QTY_EXCEEDS_RECEIPT | vendor_name |
| `problem_17_po_exhausted` | `EXCEPTION` | `EXCEPTION` | PO_EXHAUSTED, QTY_EXCEEDS_RECEIPT | PO_EXHAUSTED, QTY_EXCEEDS_RECEIPT | vendor_name |

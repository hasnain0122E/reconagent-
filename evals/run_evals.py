"""Spec 09 real-LLM eval runner against the golden dataset in evals/golden/.

Runs ingest -> extract -> validate_extract -> run_checks (+ analyze_exception grounding) using the
real configured LLM models, stopping before human interrupt() steps.

Database:
  Uses EVAL_DATABASE_URL (dedicated Neon `eval` branch) when set, or falls back to an isolated
  temporary database on TEST_DATABASE_URL (created, migrated, seeded, and dropped on exit).
  Never touches `dev` or `main` production branches.

Run from api/:
    uv run python ../evals/run_evals.py
    uv run python ../evals/run_evals.py --limit 10 --resume
    uv run python ../evals/run_evals.py --filter problem_ --upload-langsmith
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import sys
import time
import uuid
from collections import Counter
from contextlib import asynccontextmanager
from dataclasses import asdict, dataclass, field
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

import psycopg
from langgraph.checkpoint.memory import InMemorySaver
from psycopg import sql
from sqlalchemy import func, select
from sqlalchemy.engine import URL, make_url
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import selectinload
from sqlalchemy.pool import NullPool

ROOT = Path(__file__).resolve().parents[1]
API_DIR = ROOT / "api"
EVALS_DIR = ROOT / "evals"
GOLDEN_DIR = EVALS_DIR / "golden"
REPORT_JSON = EVALS_DIR / "report.json"
REPORT_MD = EVALS_DIR / "report.md"

if str(API_DIR) not in sys.path:
    sys.path.insert(0, str(API_DIR))

from alembic.config import Config  # noqa: E402

from alembic import command  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.db import CONNECT_ARGS, CONNECT_TIMEOUT  # noqa: E402
from app.graphs import invoice_graph  # noqa: E402
from app.models import (  # noqa: E402
    AgentRun,
    AuditLog,
    Invoice,
    InvoiceException,
    InvoiceLine,
    MatchResultRow,
    Vendor,
)
from app.models.enums import InvoiceSource, InvoiceStatus  # noqa: E402
from app.services.intake import check_file, store_file  # noqa: E402
from scripts.guard import refuse_production  # noqa: E402
from scripts.seed import seed, seed_id  # noqa: E402

HEADER_FIELDS = (
    "vendor_name",
    "vendor_tax_id",
    "invoice_number",
    "po_number",
    "invoice_date",
    "due_date",
    "currency",
    "subtotal",
    "tax",
    "total",
)
MONEY_FIELDS = {"subtotal", "tax", "total"}
EVAL_TODAY = date(2026, 12, 25)
CENT = Decimal("0.01")


@dataclass
class CaseResult:
    id: str
    file: str
    category: str
    problem_type: str | None
    expected_status: str
    actual_status: str
    status_ok: bool
    expected_reason_codes: list[str]
    actual_reason_codes: list[str]
    field_matches: dict[str, bool]
    field_actuals: dict[str, Any]
    lines_expected: int
    lines_actual: int
    touchless: bool
    grounding_checked: int
    grounding_failures: int
    has_audit_trail: bool
    tokens_in: int
    tokens_out: int
    cost_usd: str
    latency_s: float
    error: str | None = None
    notes: dict[str, Any] = field(default_factory=dict)


def _eval_base_url() -> tuple[URL, str]:
    settings = get_settings()
    if settings.eval_database_url:
        raw, source = settings.eval_database_url, "EVAL_DATABASE_URL"
    elif settings.test_database_url:
        raw, source = settings.test_database_url, "TEST_DATABASE_URL"
    else:
        raise RuntimeError(
            "Set EVAL_DATABASE_URL (Neon `eval` branch) or TEST_DATABASE_URL in api/.env"
        )
    refuse_production(raw)
    url = make_url(raw)
    direct = url.set(host=(url.host or "").replace("-pooler.", "."))
    return direct, source


def _to_text(url: URL) -> str:
    return url.render_as_string(hide_password=False)


def _create_temp_db(base_url: URL) -> tuple[URL, str]:
    admin_dsn = _to_text(base_url.set(drivername="postgresql"))
    db_name = f"reconagent_eval_{uuid.uuid4().hex[:10]}"
    with psycopg.connect(admin_dsn, autocommit=True, connect_timeout=CONNECT_TIMEOUT) as conn:
        conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(db_name)))
    return base_url.set(database=db_name), db_name


def _drop_temp_db(base_url: URL, db_name: str) -> None:
    admin_dsn = _to_text(base_url.set(drivername="postgresql"))
    with psycopg.connect(admin_dsn, autocommit=True, connect_timeout=CONNECT_TIMEOUT) as conn:
        drop_stmt = sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(
            sql.Identifier(db_name)
        )
        conn.execute(drop_stmt)


def _migrate_db(url: URL, raw_base: str) -> None:
    # Match conftest.py's deterministic password on TEST_DATABASE_URL for reconagent_ro.
    default_pw = "Ro1-" + hashlib.sha256(raw_base.encode()).hexdigest()
    os.environ["REPORTS_DB_PASSWORD"] = os.environ.get("REPORTS_DB_PASSWORD") or default_pw
    get_settings.cache_clear()
    cfg = Config(str(API_DIR / "alembic.ini"))
    cfg.attributes["url"] = _to_text(url)
    cfg.attributes["skip_logging"] = True
    command.upgrade(cfg, "head")


def _norm_str(value: Any) -> str:
    if value is None:
        return ""
    return " ".join(str(value).strip().lower().split())


def _field_equal(name: str, expected: Any, actual: Any) -> bool:
    if expected is None:
        return actual is None or str(actual).strip() == ""
    if actual is None:
        return False
    if name in MONEY_FIELDS:
        try:
            return abs(Decimal(str(expected)) - Decimal(str(actual))) <= CENT
        except InvalidOperation:
            return False
    if name in ("invoice_date", "due_date"):
        exp_s = expected.isoformat() if isinstance(expected, date) else str(expected)[:10]
        act_s = actual.isoformat() if isinstance(actual, date) else str(actual)[:10]
        return exp_s == act_s
    if name == "vendor_name":
        return _norm_str(expected) == _norm_str(actual)
    return str(expected).strip().upper() == str(actual).strip().upper()


async def _seed_dependency(session: AsyncSession, dep_id: str, clerk_id: uuid.UUID) -> None:
    """Insert a prior MATCHED invoice from its golden JSON so duplicate checks fire."""
    dep = json.loads((GOLDEN_DIR / f"{dep_id}.json").read_text(encoding="utf-8"))
    fields = dep["expected_fields"]
    vendor = await session.scalar(select(Vendor).where(Vendor.tax_id == fields["vendor_tax_id"]))
    inv = Invoice(
        uploaded_by=clerk_id,
        source=InvoiceSource.UPLOAD,
        status=InvoiceStatus.MATCHED,
        vendor_id=vendor.id if vendor else None,
        vendor_name=fields["vendor_name"],
        vendor_tax_id=fields["vendor_tax_id"],
        invoice_number=fields["invoice_number"],
        po_number=fields["po_number"],
        invoice_date=date.fromisoformat(fields["invoice_date"]),
        due_date=date.fromisoformat(fields["due_date"]),
        currency=fields["currency"],
        subtotal=Decimal(fields["subtotal"]),
        tax=Decimal(fields["tax"]),
        total=Decimal(fields["total"]),
    )
    session.add(inv)
    await session.flush()
    for line_no, line in enumerate(fields["lines"], start=1):
        session.add(
            InvoiceLine(
                invoice_id=inv.id,
                line_no=line_no,
                description=line["description"],
                qty=Decimal(line["qty"]),
                unit_price=Decimal(line["unit_price"]),
                line_total=Decimal(line["line_total"]),
            )
        )
    await session.flush()


async def _run_one_case(
    session: AsyncSession,
    golden: dict[str, Any],
    clerk_id: uuid.UUID,
) -> CaseResult:
    started = time.perf_counter()
    file_path = GOLDEN_DIR / golden["file"]
    data = file_path.read_bytes()

    if golden.get("depends_on"):
        await _seed_dependency(session, golden["depends_on"], clerk_id)

    # Patch invoice_graph to use this isolated session and fixed EVAL_TODAY for date checks.
    @asynccontextmanager
    async def _scope():
        yield session

    orig_scope = invoice_graph.session_scope
    orig_run_checks = invoice_graph.run_checks
    invoice_graph.session_scope = _scope

    async def _fixed_today_checks(s: AsyncSession, inv_id: uuid.UUID, *args: Any, **kwargs: Any):
        return await orig_run_checks(s, inv_id, *args, today=EVAL_TODAY, **kwargs)

    invoice_graph.run_checks = _fixed_today_checks
    graph = invoice_graph.build_graph(InMemorySaver())

    error: str | None = None
    invoice_id: uuid.UUID | None = None
    try:
        checked = await check_file(golden["file"], data)
        invoice = await store_file(session, checked, clerk_id)
        invoice_id = invoice.id
        await session.flush()

        if invoice.status == InvoiceStatus.RECEIVED:
            config = {"configurable": {"thread_id": str(invoice.id)}}
            await graph.ainvoke(
                {"invoice_id": str(invoice.id), "user_id": str(clerk_id)}, config=config
            )
    except Exception as exc:
        error = f"{type(exc).__name__}: {exc}"
    finally:
        invoice_graph.session_scope = orig_scope
        invoice_graph.run_checks = orig_run_checks

    latency_s = round(time.perf_counter() - started, 2)
    assert invoice_id is not None

    inv = await session.get_one(
        Invoice, invoice_id, options=[selectinload(Invoice.lines)], populate_existing=True
    )
    match_row = await session.scalar(
        select(MatchResultRow)
        .where(MatchResultRow.invoice_id == invoice_id)
        .order_by(MatchResultRow.created_at.desc())
        .limit(1)
    )
    exc_rows = list(
        await session.scalars(
            select(InvoiceException).where(InvoiceException.invoice_id == invoice_id)
        )
    )
    runs = list(await session.scalars(select(AgentRun).where(AgentRun.invoice_id == invoice_id)))
    audit_count = await session.scalar(
        select(func.count())
        .select_from(AuditLog)
        .where(AuditLog.entity == "invoice", AuditLog.entity_id == str(invoice_id))
    )

    # Post-check status: clean invoices auto-advance MATCHED -> PENDING_APPROVAL before interrupt().
    raw_status = inv.status.value if isinstance(inv.status, InvoiceStatus) else str(inv.status)
    actual_status = (
        InvoiceStatus.MATCHED.value
        if raw_status == InvoiceStatus.PENDING_APPROVAL.value
        else raw_status
    )
    actual_codes = list(match_row.reason_codes) if match_row else []
    expected_fields = golden["expected_fields"]

    field_matches: dict[str, bool] = {}
    field_actuals: dict[str, Any] = {}
    for name in HEADER_FIELDS:
        actual_val = getattr(inv, name)
        field_actuals[name] = (
            actual_val.isoformat()
            if isinstance(actual_val, date)
            else str(actual_val)
            if actual_val is not None
            else None
        )
        field_matches[name] = _field_equal(name, expected_fields.get(name), actual_val)

    tokens_in = sum(r.tokens_in for r in runs)
    tokens_out = sum(r.tokens_out for r in runs)
    cost = sum((Decimal(r.cost_usd) for r in runs), Decimal("0"))
    grounding_checked = len(exc_rows)
    grounding_failures = sum(1 for row in exc_rows if row.ai_summary is None)
    touchless = actual_status == InvoiceStatus.MATCHED.value and not actual_codes

    return CaseResult(
        id=golden["id"],
        file=golden["file"],
        category=golden["category"],
        problem_type=golden.get("problem_type"),
        expected_status=golden["expected_status"],
        actual_status=actual_status,
        status_ok=actual_status == golden["expected_status"],
        expected_reason_codes=list(golden["expected_reason_codes"]),
        actual_reason_codes=actual_codes,
        field_matches=field_matches,
        field_actuals=field_actuals,
        lines_expected=len(expected_fields["lines"]),
        lines_actual=len(inv.lines),
        touchless=touchless,
        grounding_checked=grounding_checked,
        grounding_failures=grounding_failures,
        has_audit_trail=(audit_count or 0) > 0,
        tokens_in=tokens_in,
        tokens_out=tokens_out,
        cost_usd=str(cost.quantize(Decimal("0.0001"))),
        latency_s=latency_s,
        error=error,
    )


def summarize(results: list[CaseResult], model_main: str, model_small: str) -> dict[str, Any]:
    total = len(results)
    per_field: dict[str, float] = {}
    field_hits = 0
    field_total = 0
    for name in HEADER_FIELDS:
        hits = sum(1 for r in results if r.field_matches.get(name))
        per_field[name] = round(hits / total, 4) if total else 0.0
        field_hits += hits
        field_total += total
    overall_field_acc = round(field_hits / field_total, 4) if field_total else 0.0

    status_acc = round(sum(1 for r in results if r.status_ok) / total, 4) if total else 0.0

    # Micro precision/recall on reason codes.
    tp = fp = fn = 0
    for r in results:
        exp, act = set(r.expected_reason_codes), set(r.actual_reason_codes)
        tp += len(exp & act)
        fp += len(act - exp)
        fn += len(exp - act)
    precision = round(tp / (tp + fp), 4) if (tp + fp) else 1.0
    recall = round(tp / (tp + fn), 4) if (tp + fn) else 1.0
    f1 = round(2 * precision * recall / (precision + recall), 4) if (precision + recall) else 0.0

    clean_cases = [r for r in results if r.expected_status == "MATCHED"]
    touchless_rate = (
        round(sum(1 for r in clean_cases if r.touchless) / len(clean_cases), 4)
        if clean_cases
        else 0.0
    )

    bad_cases = [r for r in results if r.expected_status != "MATCHED"]
    bad_marked_matched = [r.id for r in bad_cases if r.actual_status == "MATCHED"]

    dup_cases = [r for r in results if r.problem_type in ("exact_duplicate", "near_duplicate")]
    dups_caught = sum(
        1
        for r in dup_cases
        if any(c in r.actual_reason_codes for c in ("DUPLICATE", "NEAR_DUPLICATE"))
    )
    dup_catch_rate = round(dups_caught / len(dup_cases), 4) if dup_cases else 1.0

    grounding_checked = sum(r.grounding_checked for r in results)
    grounding_failures = sum(r.grounding_failures for r in results)

    costs = [Decimal(r.cost_usd) for r in results]
    total_cost = sum(costs, Decimal("0"))
    avg_cost = (total_cost / total).quantize(Decimal("0.0001")) if total else Decimal("0")

    latencies = sorted(r.latency_s for r in results)
    avg_latency = round(sum(latencies) / total, 2) if total else 0.0
    p95_latency = latencies[min(total - 1, int(total * 0.95))] if total else 0.0

    audit_rate = round(sum(1 for r in results if r.has_audit_trail) / total, 4) if total else 0.0

    by_category: dict[str, dict[str, Any]] = {}
    for cat in ("clean", "problem", "photo"):
        subset = [r for r in results if r.category == cat]
        if not subset:
            continue
        by_category[cat] = {
            "count": len(subset),
            "status_accuracy": round(sum(1 for r in subset if r.status_ok) / len(subset), 4),
            "field_accuracy": round(
                sum(sum(r.field_matches.values()) for r in subset)
                / (len(subset) * len(HEADER_FIELDS)),
                4,
            ),
        }

    return {
        "generated_at": datetime.now(UTC).isoformat(),
        "models": {"main": model_main, "small": model_small},
        "total_cases": total,
        "overall_field_accuracy": overall_field_acc,
        "per_field_accuracy": per_field,
        "status_accuracy": status_acc,
        "reason_code_precision": precision,
        "reason_code_recall": recall,
        "reason_code_f1": f1,
        "touchless_rate": touchless_rate,
        "clean_count": len(clean_cases),
        "bad_count": len(bad_cases),
        "bad_marked_matched": bad_marked_matched,
        "duplicate_catch_rate": dup_catch_rate,
        "duplicates_tested": len(dup_cases),
        "grounding_checked": grounding_checked,
        "grounding_failures": grounding_failures,
        "audit_trail_rate": audit_rate,
        "total_cost_usd": str(total_cost.quantize(Decimal("0.0001"))),
        "avg_cost_usd": str(avg_cost),
        "avg_latency_s": avg_latency,
        "p95_latency_s": p95_latency,
        "by_category": by_category,
    }


def render_markdown(summary: dict[str, Any], results: list[CaseResult]) -> str:
    def pct(v: float) -> str:
        return f"{v * 100:.1f}%"

    kpis = [
        (
            "Extraction field accuracy",
            "≥ 95%",
            pct(summary["overall_field_accuracy"]),
            "PASS" if summary["overall_field_accuracy"] >= 0.95 else "GAP",
        ),
        (
            "Touchless rate (clean invoices)",
            "≥ 70%",
            pct(summary["touchless_rate"]),
            "PASS" if summary["touchless_rate"] >= 0.70 else "GAP",
        ),
        (
            "Planted duplicates caught",
            "100%",
            f"{pct(summary['duplicate_catch_rate'])} ({summary['duplicates_tested']} tested)",
            "PASS" if summary["duplicate_catch_rate"] == 1.0 else "GAP",
        ),
        (
            "Bad invoices marked MATCHED",
            "0",
            str(len(summary["bad_marked_matched"])),
            "PASS" if len(summary["bad_marked_matched"]) == 0 else "GAP",
        ),
        (
            "Average AI cost / invoice",
            "< $0.05",
            f"${summary['avg_cost_usd']}",
            "PASS" if Decimal(summary["avg_cost_usd"]) < Decimal("0.05") else "GAP",
        ),
        (
            "Invoices with full audit trail",
            "100%",
            pct(summary["audit_trail_rate"]),
            "PASS" if summary["audit_trail_rate"] == 1.0 else "GAP",
        ),
    ]

    lines = [
        "# ReconAgent Evaluation Report",
        "",
        f"- **Generated:** {summary['generated_at']}",
        f"- **Models:** main=`{summary['models']['main']}`, small=`{summary['models']['small']}`",
        f"- **Cases evaluated:** {summary['total_cases']}",
        f"- **Total AI cost:** `${summary['total_cost_usd']}` "
        f"(avg `${summary['avg_cost_usd']}` / invoice)",
        f"- **Latency:** avg `{summary['avg_latency_s']}s`, p95 `{summary['p95_latency_s']}s`",
        "",
        "## Project KPIs (`specs/00-product.md`)",
        "",
        "| KPI | Target | Measured | Verdict |",
        "|---|---|---|---|",
    ]
    for name, target, measured, verdict in kpis:
        lines.append(f"| {name} | {target} | {measured} | **{verdict}** |")

    lines.extend(
        [
            "",
            "## Classification & Grounding Metrics",
            "",
            "| Metric | Value |",
            "|---|---|",
            f"| Status accuracy | {pct(summary['status_accuracy'])} |",
            f"| Reason-code precision | {pct(summary['reason_code_precision'])} |",
            f"| Reason-code recall | {pct(summary['reason_code_recall'])} |",
            f"| Reason-code F1 | {pct(summary['reason_code_f1'])} |",
            f"| Grounding failures | {summary['grounding_failures']} / "
            f"{summary['grounding_checked']} explanations |",
            "",
            "## Per-Field Extraction Accuracy",
            "",
            "| Field | Accuracy |",
            "|---|---|",
        ]
    )
    for field_name, acc in summary["per_field_accuracy"].items():
        lines.append(f"| `{field_name}` | {pct(acc)} |")

    if summary["by_category"]:
        lines.extend(
            [
                "",
                "## Breakdown by Category",
                "",
                "| Category | Count | Field accuracy | Status accuracy |",
                "|---|---|---|---|",
            ]
        )
        for cat, stats in summary["by_category"].items():
            lines.append(
                f"| {cat} | {stats['count']} | {pct(stats['field_accuracy'])} "
                f"| {pct(stats['status_accuracy'])} |"
            )

    mismatches = [
        r
        for r in results
        if not r.status_ok
        or set(r.expected_reason_codes) != set(r.actual_reason_codes)
        or not all(r.field_matches.values())
    ]
    if mismatches:
        lines.extend(
            [
                "",
                f"## Cases with Gaps ({len(mismatches)})",
                "",
                "| Case | Expected status | Actual status "
                "| Expected codes | Actual codes | Field misses |",
                "|---|---|---|---|---|---|",
            ]
        )
        for r in mismatches:
            missed = [k for k, ok in r.field_matches.items() if not ok]
            lines.append(
                f"| `{r.id}` | `{r.expected_status}` | `{r.actual_status}` | "
                f"{', '.join(r.expected_reason_codes) or '—'} | "
                f"{', '.join(r.actual_reason_codes) or '—'} | "
                f"{', '.join(missed) or '—'} |"
            )

    lines.append("")
    return "\n".join(lines)


def _upload_langsmith(summary: dict[str, Any], results: list[CaseResult]) -> None:
    settings = get_settings()
    if not settings.langsmith_api_key:
        print("Skipping LangSmith upload: LANGSMITH_API_KEY is not set.")
        return
    from langsmith import Client

    client = Client(api_key=settings.langsmith_api_key)
    dataset_name = "reconagent-golden-v1"
    existing = list(client.list_datasets(dataset_name=dataset_name))
    dataset = (
        existing[0]
        if existing
        else client.create_dataset(
            dataset_name=dataset_name,
            description="ReconAgent Spec 09 golden invoice evaluation set (60 files).",
        )
    )
    for r in results:
        client.create_example(
            inputs={"id": r.id, "file": r.file, "category": r.category},
            outputs={
                "expected_status": r.expected_status,
                "actual_status": r.actual_status,
                "status_ok": r.status_ok,
                "field_matches": r.field_matches,
                "cost_usd": r.cost_usd,
            },
            dataset_id=dataset.id,
        )
    print(f"Uploaded {len(results)} results to LangSmith dataset `{dataset_name}`.")


def _save_reports(results: list[CaseResult], model_main: str, model_small: str) -> dict[str, Any]:
    summary = summarize(results, model_main, model_small)
    payload = {"summary": summary, "results": [asdict(r) for r in results]}
    REPORT_JSON.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    REPORT_MD.write_text(render_markdown(summary, results), encoding="utf-8")
    return summary


async def run_all(args: argparse.Namespace) -> None:
    settings = get_settings()
    if not settings.groq_api_key:
        raise RuntimeError("GROQ_API_KEY must be set in api/.env to run real-LLM evals")

    golden_files = sorted(GOLDEN_DIR.glob("*.json"))
    if args.cases:
        wanted = {c.strip() for c in args.cases.split(",") if c.strip()}
        golden_files = [p for p in golden_files if p.stem in wanted]
    if args.filter:
        golden_files = [p for p in golden_files if args.filter in p.stem]
    if args.limit:
        golden_files = golden_files[: args.limit]
    if not golden_files:
        raise RuntimeError(f"No golden JSON files found in {GOLDEN_DIR}")

    existing_by_id: dict[str, CaseResult] = {}
    if args.resume and REPORT_JSON.exists():
        saved = json.loads(REPORT_JSON.read_text(encoding="utf-8"))
        for row in saved.get("results", []):
            existing_by_id[row["id"]] = CaseResult(**row)
        print(f"Resuming: {len(existing_by_id)} cases already recorded in {REPORT_JSON.name}")

    base_url, source = _eval_base_url()
    raw_base = (
        settings.eval_database_url if source == "EVAL_DATABASE_URL" else settings.test_database_url
    )
    print(f"Creating temporary eval database on {source}...")
    eval_url, db_name = _create_temp_db(base_url)
    try:
        _migrate_db(eval_url, raw_base)
        engine = create_async_engine(eval_url, poolclass=NullPool, connect_args=CONNECT_ARGS)
        async with AsyncSession(engine) as seed_session:
            await seed(seed_session)
            await seed_session.commit()

        clerk_id = seed_id("user", "clerk@demo.local")
        results_by_id = dict(existing_by_id)

        async with engine.connect() as conn:
            await conn.exec_driver_sql("SET idle_in_transaction_session_timeout = 0")
            await conn.commit()

            for idx, path in enumerate(golden_files, start=1):
                golden = json.loads(path.read_text(encoding="utf-8"))
                cid = golden["id"]
                if cid in results_by_id:
                    continue

                tx = await conn.begin()
                try:
                    async with AsyncSession(
                        conn, join_transaction_mode="create_savepoint", expire_on_commit=False
                    ) as case_session:
                        res = await _run_one_case(case_session, golden, clerk_id)
                finally:
                    await tx.rollback()

                results_by_id[cid] = res
                ordered = [
                    results_by_id[p.stem] for p in golden_files if p.stem in results_by_id
                ]
                _save_reports(ordered, settings.llm_model_main, settings.llm_model_small)
                verdict = "OK" if res.status_ok else f"MISMATCH ({res.actual_status})"
                print(
                    f"[{idx}/{len(golden_files)}] {cid:34s} {verdict:22s} "
                    f"fields={sum(res.field_matches.values())}/{len(HEADER_FIELDS)} "
                    f"cost=${res.cost_usd} time={res.latency_s}s",
                    flush=True,
                )

        await engine.dispose()
        final_results = [results_by_id[p.stem] for p in golden_files if p.stem in results_by_id]
        summary = _save_reports(final_results, settings.llm_model_main, settings.llm_model_small)
        counts = Counter(r.status_ok for r in final_results)
        print(
            f"\nDone: {len(final_results)} cases | status_ok={counts[True]}/{len(final_results)} | "
            f"field_acc={summary['overall_field_accuracy']*100:.1f}% | "
            f"avg_cost=${summary['avg_cost_usd']}"
        )
        print(f"Reports written: {REPORT_MD} and {REPORT_JSON}")
        if args.upload_langsmith:
            _upload_langsmith(summary, final_results)
    finally:
        _drop_temp_db(base_url, db_name)
        print(f"Dropped temporary eval database {db_name}.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Run ReconAgent real-LLM golden evals (Spec 09).")
    parser.add_argument("--limit", type=int, default=0, help="Evaluate only the first N files.")
    parser.add_argument("--filter", type=str, default="", help="Only cases whose ID contains this.")
    parser.add_argument(
        "--cases", type=str, default="", help="Comma-separated exact case IDs to evaluate."
    )
    parser.add_argument("--resume", action="store_true", help="Skip cases already in report.json.")
    parser.add_argument("--upload-langsmith", action="store_true", help="Upload run to LangSmith.")
    args = parser.parse_args()
    asyncio.run(run_all(args))


if __name__ == "__main__":
    main()

"""Generate the Spec 09 golden dataset: 50 PDFs (30 clean + 20 planted problems) + 10 photo PNGs.

Run from api/:
    uv run --group evals python ../evals/generate_invoices.py
"""

from __future__ import annotations

import csv
import io
import json
import random
import sys
import uuid
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any

import pymupdf
from jinja2 import Environment, FileSystemLoader, select_autoescape
from PIL import Image, ImageEnhance, ImageFilter
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
API_DIR = ROOT / "api"
if str(API_DIR) not in sys.path:
    sys.path.insert(0, str(API_DIR))

from app.domain.arithmetic import recompute, to_cents  # noqa: E402
from app.domain.confidence import implausible_dates, incomplete_lines, low_confidence_fields  # noqa: E402
from app.domain.duplicates import check_duplicates  # noqa: E402
from app.domain.matching import three_way_match  # noqa: E402
from app.domain.status import status_after_checks  # noqa: E402
from app.domain.vendors import match_vendor  # noqa: E402
from app.schemas.invoice import InvoiceExtract, InvoiceLineExtract  # noqa: E402
from app.schemas.matching import (  # noqa: E402
    ExistingInvoice,
    GRNLineRecord,
    POLineRecord,
    PORecord,
    ReasonCode,
    VendorRecord,
)
from app.schemas.settings import RuleSettings  # noqa: E402

SEED_DIR = ROOT / "data" / "seed"
TEMPLATES_DIR = ROOT / "evals" / "templates"
GOLDEN_DIR = ROOT / "evals" / "golden"
LAYOUTS = ("classic.html", "modern.html", "compact.html")
EVAL_TODAY = date(2026, 12, 25)
BASE_DATE = date(2026, 12, 10)
TAX_RATE = Decimal("0.08")
FAKE_BANK_PREFIX = "440012345678"


def _load_csv(name: str) -> list[dict[str, str]]:
    with (SEED_DIR / name).open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


@dataclass
class SeedData:
    vendors: dict[str, dict[str, str]]
    pos: dict[str, dict[str, str]]
    po_lines: dict[str, list[dict[str, str]]]
    grn_qty: dict[tuple[str, str], Decimal]
    vendor_records: list[VendorRecord]

    @classmethod
    def load(cls) -> SeedData:
        vendors_list = _load_csv("vendors.csv")
        vendors = {row["code"]: row for row in vendors_list}
        pos = {row["po_number"]: row for row in _load_csv("pos.csv")}
        po_lines: dict[str, list[dict[str, str]]] = {}
        for row in _load_csv("po_lines.csv"):
            po_lines.setdefault(row["po_number"], []).append(row)
        grn_qty: dict[tuple[str, str], Decimal] = {}
        for row in _load_csv("grn_lines.csv"):
            key = (row["po_number"], row["line_no"])
            grn_qty[key] = grn_qty.get(key, Decimal(0)) + Decimal(row["qty_received"])
        vendor_records = [
            VendorRecord(
                id=_seed_uuid("vendor", row["code"]),
                name=row["name"],
                tax_id=row["tax_id"] or None,
                status=row["status"],
                hold_until=None,
            )
            for row in vendors_list
        ]
        return cls(vendors, pos, po_lines, grn_qty, vendor_records)

    def full_open_pos(self) -> list[str]:
        result: list[str] = []
        for po_number, po in self.pos.items():
            if po["status"] != "open":
                continue
            if self.vendors[po["vendor_code"]]["status"] != "active":
                continue
            lines = self.po_lines[po_number]
            if all(
                self.grn_qty.get((po_number, line["line_no"]), Decimal(0))
                >= Decimal(line["qty_ordered"])
                and Decimal(line["qty_invoiced"]) == 0
                for line in lines
            ):
                result.append(po_number)
        return sorted(result)

    def po_record(self, po_number: str) -> tuple[PORecord, list[GRNLineRecord]]:
        po = self.pos[po_number]
        lines = self.po_lines[po_number]
        po_line_records = [
            POLineRecord(
                id=_seed_uuid("po_line", po_number, line["line_no"]),
                line_no=int(line["line_no"]),
                sku=line["sku"] or None,
                description=line["description"],
                unit_price=Decimal(line["unit_price"]),
                qty_ordered=Decimal(line["qty_ordered"]),
                qty_invoiced=Decimal(line["qty_invoiced"]),
            )
            for line in lines
        ]
        grn_records = [
            GRNLineRecord(
                po_line_id=_seed_uuid("po_line", po_number, line["line_no"]),
                qty_received=self.grn_qty.get((po_number, line["line_no"]), Decimal(0)),
            )
            for line in lines
        ]
        record = PORecord(
            po_number=po_number,
            vendor_id=_seed_uuid("vendor", po["vendor_code"]),
            status=po["status"],
            currency=po["currency"],
            lines=po_line_records,
        )
        return record, grn_records


def _seed_uuid(*parts: object) -> uuid.UUID:
    return uuid.uuid5(uuid.UUID("5f0c2c1e-6d5c-4b8e-9a55-0d6c2f0f7a11"), ":".join(map(str, parts)))


@dataclass
class LineSpec:
    description: str
    qty: Decimal
    unit_price: Decimal
    line_total: Decimal


@dataclass
class CaseSpec:
    case_id: str
    category: str  # "clean" | "problem" | "photo"
    problem_type: str | None
    layout: str
    vendor_name: str
    vendor_tax_id: str | None
    vendor_email: str | None
    bank_last4: str
    invoice_number: str
    po_number: str | None
    invoice_date: date
    due_date: date
    currency: str
    lines: list[LineSpec]
    subtotal: Decimal
    tax: Decimal
    total: Decimal
    invoice_date_display: str | None = None
    due_date_display: str | None = None
    doc_title: str = "INVOICE"
    tax_label: str = "Tax (8%)"
    note: str = ""
    depends_on: str | None = None
    as_low_quality_scan: bool = False
    is_photo: bool = False
    source_case_id: str | None = None
    extra_notes: dict[str, Any] = field(default_factory=dict)

    def to_extract(self) -> InvoiceExtract:
        return InvoiceExtract(
            vendor_name=self.vendor_name,
            vendor_tax_id=self.vendor_tax_id,
            invoice_number=self.invoice_number,
            po_number=self.po_number,
            invoice_date=self.invoice_date,
            due_date=self.due_date,
            currency=self.currency,
            subtotal=self.subtotal,
            tax=self.tax,
            total=self.total,
            lines=[
                InvoiceLineExtract(
                    description=line.description,
                    qty=line.qty,
                    unit_price=line.unit_price,
                    line_total=line.line_total,
                )
                for line in self.lines
            ],
            field_confidence={
                "vendor_name": 0.99,
                "vendor_tax_id": 0.99,
                "invoice_number": 0.99,
                "po_number": 0.99,
                "invoice_date": 0.99,
                "due_date": 0.99,
                "currency": 0.99,
                "subtotal": 0.99,
                "tax": 0.99,
                "total": 0.99,
                "lines": 0.99,
            },
        )


def _po_lines_to_specs(
    seed: SeedData,
    po_number: str,
    price_factor: Decimal = Decimal(1),
    use_received_qty: bool = False,
) -> list[LineSpec]:
    specs: list[LineSpec] = []
    for row in seed.po_lines[po_number]:
        qty = (
            seed.grn_qty.get((po_number, row["line_no"]), Decimal(0))
            if use_received_qty
            else Decimal(row["qty_ordered"])
        )
        price = (Decimal(row["unit_price"]) * price_factor).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        specs.append(
            LineSpec(
                description=f"{row['sku']} {row['description']}".strip(),
                qty=qty,
                unit_price=price,
                line_total=to_cents(qty * price),
            )
        )
    return specs


def _make_po_case(
    seed: SeedData,
    case_id: str,
    category: str,
    problem_type: str | None,
    layout: str,
    po_number: str,
    invoice_number: str,
    invoice_date: date = BASE_DATE,
    lines: list[LineSpec] | None = None,
    tax_rate: Decimal = TAX_RATE,
    po_in_doc: bool = True,
    **overrides: Any,
) -> CaseSpec:
    po = seed.pos[po_number]
    vendor = seed.vendors[po["vendor_code"]]
    line_specs = lines if lines is not None else _po_lines_to_specs(seed, po_number)
    subtotal = to_cents(sum((line.line_total for line in line_specs), Decimal(0)))
    tax = to_cents(subtotal * tax_rate) if tax_rate > 0 else Decimal("0.00")
    total = to_cents(subtotal + tax)
    due = invoice_date + timedelta(days=int(vendor["payment_terms_days"]))
    params: dict[str, Any] = {
        "case_id": case_id,
        "category": category,
        "problem_type": problem_type,
        "layout": layout,
        "vendor_name": vendor["name"],
        "vendor_tax_id": vendor["tax_id"],
        "vendor_email": vendor["email"],
        "bank_last4": vendor["bank_last4"],
        "invoice_number": invoice_number,
        "po_number": po_number if po_in_doc else None,
        "invoice_date": invoice_date,
        "due_date": due,
        "currency": po["currency"],
        "lines": line_specs,
        "subtotal": subtotal,
        "tax": tax,
        "total": total,
    }
    params.update(overrides)
    return CaseSpec(**params)


def _split_multi_page_lines(seed: SeedData, po_number: str) -> list[LineSpec]:
    """Split a PO's received quantities across ~26 clean lines so the PDF spans 2+ pages."""
    specs: list[LineSpec] = []
    for row in seed.po_lines[po_number]:
        total_qty = int(Decimal(row["qty_ordered"]))
        price = Decimal(row["unit_price"])
        desc = f"{row['sku']} {row['description']}".strip()
        chunks = min(total_qty, 9)
        base, rem = divmod(total_qty, chunks)
        for idx in range(chunks):
            qty = Decimal(base + (1 if idx < rem else 0))
            specs.append(
                LineSpec(
                    description=f"{desc} (Batch {idx + 1})",
                    qty=qty,
                    unit_price=price,
                    line_total=to_cents(qty * price),
                )
            )
    return specs


def _total_variance_only_lines(seed: SeedData, po_number: str) -> list[LineSpec]:
    """Every unit price stays within min(2%, $5) tolerance, while total exceeds min(1%, $25)."""
    specs: list[LineSpec] = []
    for row in seed.po_lines[po_number]:
        qty = Decimal(row["qty_ordered"])
        po_price = Decimal(row["unit_price"])
        allowed = min(po_price * Decimal("0.02"), Decimal("5.00"))
        # Bump by 85% of allowed per-unit tolerance: passes R-15, fails R-17 total (>1%).
        bumped = to_cents(po_price + allowed * Decimal("0.85"))
        specs.append(
            LineSpec(
                description=f"{row['sku']} {row['description']}".strip(),
                qty=qty,
                unit_price=bumped,
                line_total=to_cents(qty * bumped),
            )
        )
    return specs


def build_cases(seed: SeedData) -> list[CaseSpec]:
    full_pos = seed.full_open_pos()
    assert len(full_pos) >= 31, f"Expected at least 31 full open POs, found {len(full_pos)}"

    cases: list[CaseSpec] = []

    # 1) 30 clean PDFs mapped 1-to-1 to the first 30 full_open POs.
    for idx in range(30):
        po_number = full_pos[idx]
        inv_date = BASE_DATE - timedelta(days=idx % 12)
        cases.append(
            _make_po_case(
                seed,
                case_id=f"clean_{idx + 1:02d}",
                category="clean",
                problem_type=None,
                layout=LAYOUTS[idx % len(LAYOUTS)],
                po_number=po_number,
                invoice_number=f"INV-G{idx + 1:03d}-{po_number[3:]}",
                invoice_date=inv_date,
            )
        )

    # 2) 20 planted-problem PDFs covering every single edge case in Spec 09.
    # 01: price variance (+10%)
    cases.append(
        _make_po_case(
            seed,
            case_id="problem_01_price_variance",
            category="problem",
            problem_type="price_variance",
            layout="classic.html",
            po_number=full_pos[30],
            invoice_number="INV-P001-PV",
            lines=_po_lines_to_specs(seed, full_pos[30], price_factor=Decimal("1.10")),
        )
    )

    # 02: qty over receipt (PO-1003 delivered short in seed data)
    cases.append(
        _make_po_case(
            seed,
            case_id="problem_02_qty_over_receipt",
            category="problem",
            problem_type="qty_over_receipt",
            layout="modern.html",
            po_number="PO-1003",
            invoice_number="INV-P002-QTY",
        )
    )

    # 03: missing PO (> $500)
    cases.append(
        _make_po_case(
            seed,
            case_id="problem_03_missing_po",
            category="problem",
            problem_type="missing_po",
            layout="compact.html",
            po_number="PO-1002",
            invoice_number="INV-P003-NOPO",
            po_in_doc=False,
        )
    )

    # 04: unordered item added to valid PO
    p04_lines = _po_lines_to_specs(seed, "PO-1004") + [
        LineSpec(
            "EXP-999 Emergency Rush Freight Surcharge",
            Decimal("1"),
            Decimal("145.00"),
            Decimal("145.00"),
        )
    ]
    cases.append(
        _make_po_case(
            seed,
            case_id="problem_04_unordered_item",
            category="problem",
            problem_type="unordered_item",
            layout="classic.html",
            po_number="PO-1004",
            invoice_number="INV-P004-UNORD",
            lines=p04_lines,
        )
    )

    # 05: arithmetic error (stated total +$50 above subtotal + tax)
    p05_base = _make_po_case(
        seed,
        case_id="problem_05_arithmetic_error",
        category="problem",
        problem_type="arithmetic_error",
        layout="modern.html",
        po_number="PO-1005",
        invoice_number="INV-P005-ARITH",
    )
    p05_base.total = to_cents(p05_base.total + Decimal("50.00"))
    cases.append(p05_base)

    # 06: exact duplicate of clean_01 (same vendor & invoice number, different layout/PDF hash)
    c1 = cases[0]
    cases.append(
        _make_po_case(
            seed,
            case_id="problem_06_exact_duplicate",
            category="problem",
            problem_type="exact_duplicate",
            layout="modern.html",
            po_number=c1.po_number or "PO-1002",
            invoice_number=c1.invoice_number,
            invoice_date=c1.invoice_date,
            depends_on=c1.case_id,
            note="Duplicate copy resent per request.",
        )
    )

    # 07: near duplicate of clean_02 (normalized invoice number + date +2d + same total)
    c2 = cases[1]
    near_num = c2.invoice_number.replace("G002", "G2").replace("-", " ").lower()
    cases.append(
        _make_po_case(
            seed,
            case_id="problem_07_near_duplicate",
            category="problem",
            problem_type="near_duplicate",
            layout="compact.html",
            po_number=c2.po_number or "PO-1004",
            invoice_number=near_num,
            invoice_date=c2.invoice_date + timedelta(days=2),
            depends_on=c2.case_id,
            note="Revised formatting copy.",
        )
    )

    # 08: unknown vendor (not in vendors.csv)
    p08_lines = [
        LineSpec("Consulting Calibration Visit", Decimal("2"), Decimal("180.00"), Decimal("360.00"))
    ]
    cases.append(
        CaseSpec(
            case_id="problem_08_unknown_vendor",
            category="problem",
            problem_type="unknown_vendor",
            layout="classic.html",
            vendor_name="Mirage Wholesale Supply LLC",
            vendor_tax_id="99-0001122",
            vendor_email="ar@miragewholesale.example.com",
            bank_last4="8811",
            invoice_number="INV-P008-UNK",
            po_number=None,
            invoice_date=BASE_DATE,
            due_date=BASE_DATE + timedelta(days=30),
            currency="USD",
            lines=p08_lines,
            subtotal=Decimal("360.00"),
            tax=Decimal("28.80"),
            total=Decimal("388.80"),
        )
    )

    # 09: inactive vendor (V018 Redwood Janitorial)
    v18 = seed.vendors["V018"]
    p09_lines = [
        LineSpec("Monthly Restroom Restock Kit", Decimal("4"), Decimal("75.00"), Decimal("300.00"))
    ]
    cases.append(
        CaseSpec(
            case_id="problem_09_inactive_vendor",
            category="problem",
            problem_type="inactive_vendor",
            layout="modern.html",
            vendor_name=v18["name"],
            vendor_tax_id=v18["tax_id"],
            vendor_email=v18["email"],
            bank_last4=v18["bank_last4"],
            invoice_number="INV-P009-INACT",
            po_number=None,
            invoice_date=BASE_DATE,
            due_date=BASE_DATE + timedelta(days=30),
            currency="USD",
            lines=p09_lines,
            subtotal=Decimal("300.00"),
            tax=Decimal("24.00"),
            total=Decimal("324.00"),
        )
    )

    # 10: credit note (negative total)
    p10_lines = [
        LineSpec(
            "Credit Adjustment — Returned Damaged Cartons",
            Decimal("1"),
            Decimal("-250.00"),
            Decimal("-250.00"),
        )
    ]
    cases.append(
        _make_po_case(
            seed,
            case_id="problem_10_credit_note",
            category="problem",
            problem_type="credit_note",
            layout="classic.html",
            po_number="PO-1006",
            invoice_number="CRN-P010-2026",
            lines=p10_lines,
            tax_rate=Decimal("0"),
            doc_title="CREDIT NOTE",
            tax_label="Tax",
            note="Credit memo applied to prior shipment.",
        )
    )

    # 11: multi-page lines (2+ pages, clean matching sum)
    cases.append(
        _make_po_case(
            seed,
            case_id="problem_11_multi_page",
            category="problem",
            problem_type="multi_page",
            layout="classic.html",
            po_number="PO-1007",
            invoice_number="INV-P011-MULTI",
            lines=_split_multi_page_lines(seed, "PO-1007"),
        )
    )

    # 12: tax-inclusive prices (+8% baked into unit prices, tax=0.00 -> fails R-15 & R-17)
    cases.append(
        _make_po_case(
            seed,
            case_id="problem_12_tax_inclusive",
            category="problem",
            problem_type="tax_inclusive",
            layout="modern.html",
            po_number="PO-1010",
            invoice_number="INV-P012-TAXINC",
            lines=_po_lines_to_specs(seed, "PO-1010", price_factor=Decimal("1.08")),
            tax_rate=Decimal("0"),
            tax_label="Tax (included in unit prices)",
            note="All unit prices shown are tax-inclusive (8% sales tax included).",
        )
    )

    # 13: ambiguous date format (06/04/2026 — could be June 4 or April 6, nothing settles it)
    cases.append(
        _make_po_case(
            seed,
            case_id="problem_13_ambiguous_date",
            category="problem",
            problem_type="ambiguous_date",
            layout="compact.html",
            po_number="PO-1011",
            invoice_number="INV-P013-DATE",
            invoice_date=date(2026, 6, 4),
            due_date=date(2026, 7, 4),
            invoice_date_display="06/04/2026",
            due_date_display="07/04/2026",
            extra_notes={"ambiguous_date": True},
        )
    )

    # 14: discount + shipping lines added alongside PO lines
    p14_lines = _po_lines_to_specs(seed, "PO-1012") + [
        LineSpec("Palletized Freight & Shipping", Decimal("1"), Decimal("65.00"), Decimal("65.00")),
        LineSpec(
            "Preferred Customer Volume Discount", Decimal("1"), Decimal("-25.00"), Decimal("-25.00")
        ),
    ]
    cases.append(
        _make_po_case(
            seed,
            case_id="problem_14_discount_shipping",
            category="problem",
            problem_type="discount_shipping",
            layout="modern.html",
            po_number="PO-1012",
            invoice_number="INV-P014-SHIP",
            lines=p14_lines,
        )
    )

    # 15: future invoice date (> EVAL_TODAY -> LOW_CONFIDENCE)
    cases.append(
        _make_po_case(
            seed,
            case_id="problem_15_future_date",
            category="problem",
            problem_type="future_date",
            layout="classic.html",
            po_number="PO-1013",
            invoice_number="INV-P015-FUT",
            invoice_date=date(2027, 6, 15),
            due_date=date(2027, 7, 15),
        )
    )

    # 16: due date before invoice date -> LOW_CONFIDENCE
    cases.append(
        _make_po_case(
            seed,
            case_id="problem_16_due_before_invoice",
            category="problem",
            problem_type="due_before_invoice",
            layout="compact.html",
            po_number="PO-1015",
            invoice_number="INV-P016-DUE",
            invoice_date=date(2026, 12, 15),
            due_date=date(2026, 12, 1),
        )
    )

    # 17: PO exhausted (PO-1001 is closed in seed data)
    cases.append(
        _make_po_case(
            seed,
            case_id="problem_17_po_exhausted",
            category="problem",
            problem_type="po_exhausted",
            layout="classic.html",
            po_number="PO-1001",
            invoice_number="INV-P017-EXH",
        )
    )

    # 18: partial delivery billed accurately for received quantities (PO-1036 -> MATCHED)
    cases.append(
        _make_po_case(
            seed,
            case_id="problem_18_partial_delivery",
            category="problem",
            problem_type="partial_delivery",
            layout="modern.html",
            po_number="PO-1036",
            invoice_number="INV-P018-PART",
            lines=_po_lines_to_specs(seed, "PO-1036", use_received_qty=True),
            note="Billed for partial shipment received to date.",
        )
    )

    # 19: total variance only (each unit price within R-15, cumulative total exceeds R-17)
    cases.append(
        _make_po_case(
            seed,
            case_id="problem_19_total_variance_only",
            category="problem",
            problem_type="total_variance_only",
            layout="compact.html",
            po_number="PO-1016",
            invoice_number="INV-P019-TOT",
            lines=_total_variance_only_lines(seed, "PO-1016"),
        )
    )

    # 20: low-quality scanned PDF (rasterized + degraded, forces vision path)
    cases.append(
        _make_po_case(
            seed,
            case_id="problem_20_low_quality_scan",
            category="problem",
            problem_type="low_quality_scan",
            layout="classic.html",
            po_number="PO-1017",
            invoice_number="INV-P020-SCAN",
            as_low_quality_scan=True,
        )
    )

    # 3) 10 phone-photo style PNGs (7 clean + 3 problems) rendered from above cases.
    photo_sources = [
        cases[0],
        cases[3],
        cases[6],
        cases[9],
        cases[12],
        cases[15],
        cases[18],
        cases[30],  # price variance
        cases[31],  # qty over receipt
        cases[32],  # missing PO
    ]
    for idx, src in enumerate(photo_sources, start=1):
        cases.append(
            CaseSpec(
                case_id=f"photo_{idx:02d}",
                category="photo",
                problem_type=src.problem_type,
                layout=src.layout,
                vendor_name=src.vendor_name,
                vendor_tax_id=src.vendor_tax_id,
                vendor_email=src.vendor_email,
                bank_last4=src.bank_last4,
                invoice_number=f"{src.invoice_number}-PH{idx:02d}",
                po_number=src.po_number,
                invoice_date=src.invoice_date,
                due_date=src.due_date,
                currency=src.currency,
                lines=src.lines,
                subtotal=src.subtotal,
                tax=src.tax,
                total=src.total,
                invoice_date_display=src.invoice_date_display,
                due_date_display=src.due_date_display,
                doc_title=src.doc_title,
                tax_label=src.tax_label,
                note=src.note,
                is_photo=True,
                source_case_id=src.case_id,
            )
        )

    return cases


def compute_expected(
    seed: SeedData, case: CaseSpec, prior_by_id: dict[str, CaseSpec]
) -> tuple[str, list[str]]:
    """Use the real pure-Python domain rules to compute exact expected status & reason codes."""
    settings = RuleSettings()
    extract = case.to_extract()
    codes: list[ReasonCode] = []

    vendor = match_vendor(extract, seed.vendor_records)
    if vendor.vendor_id is None:
        codes.append(ReasonCode.UNKNOWN_VENDOR)
    else:
        if vendor.blocked:
            codes.append(ReasonCode.VENDOR_BLOCKED)
        existing: list[ExistingInvoice] = []
        if case.depends_on and case.depends_on in prior_by_id:
            prior = prior_by_id[case.depends_on]
            prior_vendor = match_vendor(prior.to_extract(), seed.vendor_records)
            if prior_vendor.vendor_id is not None:
                existing.append(
                    ExistingInvoice(
                        id=_seed_uuid("golden", prior.case_id),
                        vendor_id=prior_vendor.vendor_id,
                        invoice_number=prior.invoice_number,
                        invoice_date=prior.invoice_date,
                        total=prior.total,
                    )
                )
        dup = check_duplicates(
            ExistingInvoice(
                id=_seed_uuid("golden", case.case_id),
                vendor_id=vendor.vendor_id,
                invoice_number=extract.invoice_number,
                invoice_date=extract.invoice_date,
                total=extract.total,
            ),
            existing,
            settings.near_dup_days,
        )
        if dup.reason:
            codes.append(dup.reason)

    if not recompute(extract).ok:
        codes.append(ReasonCode.ARITHMETIC_MISMATCH)

    unsure = (
        low_confidence_fields(extract)
        + incomplete_lines(extract)
        + implausible_dates(extract, EVAL_TODAY)
    )
    if unsure or case.extra_notes.get("ambiguous_date"):
        codes.append(ReasonCode.LOW_CONFIDENCE)

    po_rec, grn_recs = (
        seed.po_record(extract.po_number)
        if extract.po_number and extract.po_number in seed.pos
        else (None, [])
    )
    match = three_way_match(extract, po_rec, grn_recs, settings, vendor.vendor_id)
    codes.extend(match.reason_codes)

    unique_codes = list(dict.fromkeys(codes))
    status = status_after_checks(unique_codes)
    return status.value, [code.value for code in unique_codes]


def _render_html(env: Environment, case: CaseSpec) -> str:
    template = env.get_template(case.layout)
    return template.render(
        vendor_name=case.vendor_name,
        vendor_tax_id=case.vendor_tax_id,
        vendor_email=case.vendor_email,
        bank_account=f"{FAKE_BANK_PREFIX}{case.bank_last4}",
        invoice_number=case.invoice_number,
        po_number=case.po_number,
        invoice_date_display=case.invoice_date_display or case.invoice_date.isoformat(),
        due_date_display=case.due_date_display or case.due_date.isoformat(),
        currency=case.currency,
        lines=[
            {
                "description": line.description,
                "qty": str(line.qty),
                "unit_price": f"{line.unit_price:,.2f}",
                "line_total": f"{line.line_total:,.2f}",
            }
            for line in case.lines
        ],
        subtotal=f"{case.subtotal:,.2f}",
        tax=f"{case.tax:,.2f}",
        total=f"{case.total:,.2f}",
        doc_title=case.doc_title,
        tax_label=case.tax_label,
        note=case.note,
    )


def _degrade_image(png_bytes: bytes, rng: random.Random, *, strong: bool = False) -> bytes:
    """Apply realistic phone-photo / scanner artifacts: rotation (2-5°), blur, slight noise."""
    img = Image.open(io.BytesIO(png_bytes)).convert("RGB")
    angle = rng.uniform(2.0, 4.8) * rng.choice([-1, 1])
    img = img.rotate(angle, expand=True, fillcolor=(244, 242, 236))
    img = ImageEnhance.Brightness(img).enhance(rng.uniform(0.92, 1.04))
    img = ImageEnhance.Contrast(img).enhance(rng.uniform(0.88, 0.98))
    img = img.filter(ImageFilter.GaussianBlur(radius=1.1 if strong else 0.7))

    # Add subtle deterministic grain noise without numpy dependency.
    pixels = img.load()
    assert pixels is not None
    w, h = img.size
    spread = 14 if strong else 8
    step = 2
    for y in range(0, h, step):
        for x in range(0, w, step):
            r, g, b = pixels[x, y]
            delta = rng.randint(-spread, spread)
            pixels[x, y] = (
                max(0, min(255, r + delta)),
                max(0, min(255, g + delta)),
                max(0, min(255, b + delta)),
            )

    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def _pdf_to_degraded_scan_pdf(pdf_bytes: bytes, rng: random.Random) -> bytes:
    """Rasterize every page of a PDF into a noisy, low-DPI scanned PDF with no text layer."""
    src = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    dst = pymupdf.open()
    for page in src:
        raw_png = page.get_pixmap(dpi=115, alpha=False).tobytes("png")
        degraded = _degrade_image(raw_png, rng, strong=True)
        out_page = dst.new_page(width=page.rect.width, height=page.rect.height)
        out_page.insert_image(out_page.rect, stream=degraded)
    result = dst.tobytes(deflate=True, garbage=4)
    src.close()
    dst.close()
    return result


def _pdf_first_page_to_photo_png(pdf_bytes: bytes, rng: random.Random) -> bytes:
    src = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    raw_png = src[0].get_pixmap(dpi=145, alpha=False).tobytes("png")
    src.close()
    return _degrade_image(raw_png, rng, strong=False)


def _launch_browser(pw: Any) -> Any:
    try:
        return pw.chromium.launch(channel="chrome", headless=True)
    except Exception:
        return pw.chromium.launch(headless=True)


def generate() -> None:
    GOLDEN_DIR.mkdir(parents=True, exist_ok=True)
    for existing in GOLDEN_DIR.glob("*"):
        if existing.is_file():
            existing.unlink()

    seed = SeedData.load()
    cases = build_cases(seed)
    by_id = {case.case_id: case for case in cases}
    env = Environment(
        loader=FileSystemLoader(str(TEMPLATES_DIR)),
        autoescape=select_autoescape(["html"]),
    )
    rng = random.Random(20260909)

    with sync_playwright() as pw:
        browser = _launch_browser(pw)
        page = browser.new_page()

        for case in cases:
            html = _render_html(env, case)
            page.set_content(html, wait_until="load")
            pdf_bytes = page.pdf(format="Letter", print_background=True)

            if case.is_photo:
                filename = f"{case.case_id}.png"
                (GOLDEN_DIR / filename).write_bytes(_pdf_first_page_to_photo_png(pdf_bytes, rng))
            elif case.as_low_quality_scan:
                filename = f"{case.case_id}.pdf"
                (GOLDEN_DIR / filename).write_bytes(_pdf_to_degraded_scan_pdf(pdf_bytes, rng))
            else:
                filename = f"{case.case_id}.pdf"
                (GOLDEN_DIR / filename).write_bytes(pdf_bytes)

            expected_status, expected_codes = compute_expected(seed, case, by_id)
            golden = {
                "id": case.case_id,
                "file": filename,
                "category": case.category,
                "problem_type": case.problem_type,
                "layout": case.layout,
                "depends_on": case.depends_on,
                "expected_status": expected_status,
                "expected_reason_codes": expected_codes,
                "expected_fields": {
                    "vendor_name": case.vendor_name,
                    "vendor_tax_id": case.vendor_tax_id,
                    "invoice_number": case.invoice_number,
                    "po_number": case.po_number,
                    "invoice_date": case.invoice_date.isoformat(),
                    "due_date": case.due_date.isoformat(),
                    "currency": case.currency,
                    "subtotal": str(case.subtotal),
                    "tax": str(case.tax),
                    "total": str(case.total),
                    "lines": [
                        {
                            "description": line.description,
                            "qty": str(line.qty),
                            "unit_price": str(line.unit_price),
                            "line_total": str(line.line_total),
                        }
                        for line in case.lines
                    ],
                },
            }
            (GOLDEN_DIR / f"{case.case_id}.json").write_text(
                json.dumps(golden, indent=2) + "\n", encoding="utf-8"
            )

        browser.close()

    pdfs = list(GOLDEN_DIR.glob("*.pdf"))
    pngs = list(GOLDEN_DIR.glob("*.png"))
    jsons = list(GOLDEN_DIR.glob("*.json"))
    print(
        f"Generated {len(pdfs)} PDFs, {len(pngs)} photo PNGs, "
        f"{len(jsons)} golden JSONs in {GOLDEN_DIR}"
    )


if __name__ == "__main__":
    generate()

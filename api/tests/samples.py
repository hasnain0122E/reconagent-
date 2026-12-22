"""Sample files, and the answer a model should give for the clean one."""

from pathlib import Path
from typing import Any

import pymupdf

INVOICES = Path(__file__).parent / "fixtures" / "invoices"
FULL_ACCOUNT = "4400123456789012"


def sample(name: str) -> bytes:
    return (INVOICES / name).read_bytes()


def pdf(*pages: str) -> bytes:
    """A PDF with this text on its pages."""
    document = pymupdf.open()
    for text in pages:
        document.new_page().insert_text((50, 60), text)
    return document.tobytes()


def clean_answer(**changes: Any) -> dict[str, Any]:
    """What clean_po1002.pdf says, as the model would return it."""
    rows = _clean_rows()
    subtotal = round(sum(row["line_total"] for row in rows), 2)
    tax = round(subtotal * 0.08, 2)
    confident = ("vendor_name", "invoice_number", "invoice_date", "total", "lines")
    return {
        "vendor_name": "Bright Pak Limited",
        "invoice_number": "INV-1002-CLE",
        "invoice_date": "2026-12-15",
        "po_number": "PO-1002",
        "currency": "USD",
        "lines": rows,
        "subtotal": subtotal,
        "tax": tax,
        "total": round(subtotal + tax, 2),
        "field_confidence": dict.fromkeys(confident, 0.99),
    } | changes


def _clean_rows() -> list[dict[str, Any]]:
    text = pymupdf.open(stream=sample("clean_po1002.pdf"), filetype="pdf")[0].get_text()
    cells = text.split("Amount\n")[1].split("Subtotal")[0].strip().split("\n")
    rows = [cells[i : i + 4] for i in range(0, len(cells), 4)]
    return [
        {
            "description": description,
            "qty": float(qty),
            "unit_price": float(price.replace(",", "")),
            "line_total": float(total.replace(",", "")),
        }
        for description, qty, price, total in rows
    ]

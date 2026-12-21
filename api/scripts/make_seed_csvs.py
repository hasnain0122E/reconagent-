"""Generate data/seed/*.csv. Same random seed, so the same files every time.

Run: uv run python -m scripts.make_seed_csvs
"""

import csv
import random
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

SEED_DIR = Path(__file__).resolve().parents[2] / "data" / "seed"
FIRST_ORDER_DATE = date(2026, 9, 1)

PO_COUNT = 50
POS_WITH_GRN = 40
SPLIT_POS = {5, 17}  # received in two deliveries
PARTIAL_POS = {3, 9, 14, 22, 28, 36}  # received short
CLOSED_POS = {1, 8, 20}  # closed and fully invoiced

# name, status, payment terms, early discount fraction, early discount days
VENDORS = [
    ("BrightPak Ltd", "active", 30, "0.02", 10),
    ("Bright Pak Limited", "active", 30, "", ""),  # similar name on purpose (R-09)
    ("Northwind Paper Co", "active", 30, "", ""),
    ("Cedar Valley Foods", "active", 14, "", ""),
    ("Apex Office Supplies", "active", 30, "0.01", 15),
    ("Harbor Freight Partners", "active", 45, "", ""),
    ("Summit Cleaning Products", "active", 30, "", ""),
    ("Pioneer Packaging Inc", "active", 60, "0.02", 10),
    ("Lakeside Electrical", "active", 30, "", ""),
    ("Granite Tools and Hardware", "active", 30, "", ""),
    ("Evergreen Pallets", "active", 15, "", ""),
    ("Metro Label Printing", "active", 30, "", ""),
    ("Coastal Beverage Supply", "active", 21, "", ""),
    ("Silverline Logistics", "active", 30, "", ""),
    ("Oakridge Furniture", "active", 45, "0.015", 10),
    ("Delta Safety Equipment", "active", 30, "", ""),
    ("Quantum IT Services", "active", 30, "", ""),
    ("Redwood Janitorial", "inactive", 30, "", ""),
    ("Old Mill Trading", "inactive", 30, "", ""),
    ("Falcon Industrial Parts", "on_hold", 30, "", ""),
]
ACTIVE_VENDORS = 17

# sku, description, lowest price, highest price
PRODUCTS = [
    ("BOX-S", "Corrugated box small", 1, 3),
    ("BOX-L", "Corrugated box large", 3, 8),
    ("TAPE-48", "Packing tape 48mm", 2, 5),
    ("WRAP-ST", "Stretch wrap roll", 9, 20),
    ("PAL-EU", "Euro pallet", 12, 30),
    ("LBL-4X6", "Shipping labels 4x6 roll", 8, 18),
    ("PAP-A4", "A4 copy paper case", 25, 45),
    ("CLN-FLR", "Floor cleaner 5L", 11, 24),
    ("GLV-NIT", "Nitrile gloves box of 100", 7, 16),
    ("HLM-STD", "Safety helmet", 14, 35),
    ("LMP-LED", "LED tube 1200mm", 6, 15),
    ("DRL-18V", "Cordless drill 18V", 85, 190),
    ("CHR-OFF", "Office chair", 95, 260),
    ("DSK-160", "Standing desk 160cm", 280, 520),
    ("SCN-BAR", "Barcode scanner", 110, 240),
    ("RCK-HD", "Heavy duty shelving rack", 150, 380),
]


def _write(name: str, header: list[str], rows: list[list[object]]) -> None:
    with (SEED_DIR / name).open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(header)
        writer.writerows(rows)


def _vendor_rows(rng: random.Random) -> list[list[object]]:
    rows = []
    for number, (name, status, terms, pct, days) in enumerate(VENDORS, start=1):
        slug = "".join(c for c in name.lower() if c.isalnum())
        tax_id = f"{rng.randint(10, 99)}-{rng.randint(1000000, 9999999)}"
        # example.com is reserved, so these addresses can never reach a real company.
        email = f"billing@{slug}.example.com"
        code = f"V{number:03d}"
        last4 = f"{rng.randint(0, 9999):04d}"
        rows.append([code, name, tax_id, email, last4, status, terms, pct, days])
    return rows


def _received(number: int, ordered: int) -> list[int]:
    """Quantity received in each delivery for one PO line."""
    if number in SPLIT_POS:
        first = ordered * 6 // 10
        return [first, ordered - first]
    if number in PARTIAL_POS:
        return [ordered * 7 // 10]
    return [ordered]


def main() -> None:
    rng = random.Random(20260901)
    SEED_DIR.mkdir(parents=True, exist_ok=True)
    pos, po_lines, grns, grn_lines = [], [], [], []

    for number in range(1, PO_COUNT + 1):
        po_number = f"PO-{1000 + number}"
        # The first 17 POs cover every active vendor once.
        vendor = number if number <= ACTIVE_VENDORS else rng.randint(1, ACTIVE_VENDORS)
        ordered_on = FIRST_ORDER_DATE + timedelta(days=number + rng.randint(0, 5))
        closed = number in CLOSED_POS
        status = "closed" if closed else "open"
        pos.append([po_number, f"V{vendor:03d}", status, ordered_on.isoformat(), "USD"])

        deliveries: dict[int, list[list[object]]] = {}
        for line_no, product in enumerate(rng.sample(PRODUCTS, rng.randint(1, 6)), start=1):
            sku, description, low, high = product
            qty = rng.randint(2, 12) * 5
            price = Decimal(rng.randint(low * 100, high * 100)) / 100
            invoiced = qty if closed else 0
            po_lines.append([po_number, line_no, sku, description, qty, f"{price:.2f}", invoiced])
            if number <= POS_WITH_GRN:
                for delivery, received in enumerate(_received(number, qty), start=1):
                    deliveries.setdefault(delivery, []).append([line_no, received])

        for delivery, lines in deliveries.items():
            grn_number = f"GRN-{1000 + number}-{delivery}"
            received_on = ordered_on + timedelta(days=5 * delivery + rng.randint(0, 3))
            grns.append([grn_number, po_number, received_on.isoformat()])
            grn_lines.extend([grn_number, po_number, *line] for line in lines)

    _write(
        "vendors.csv",
        ["code", "name", "tax_id", "email", "bank_last4", "status", "payment_terms_days"]
        + ["early_discount_pct", "early_discount_days"],
        _vendor_rows(rng),
    )
    _write("pos.csv", ["po_number", "vendor_code", "status", "order_date", "currency"], pos)
    _write(
        "po_lines.csv",
        ["po_number", "line_no", "sku", "description", "qty_ordered", "unit_price"]
        + ["qty_invoiced"],
        po_lines,
    )
    _write("grns.csv", ["grn_number", "po_number", "received_date"], grns)
    _write("grn_lines.csv", ["grn_number", "po_number", "line_no", "qty_received"], grn_lines)
    print(f"{len(VENDORS)} vendors, {len(pos)} POs, {len(po_lines)} PO lines, {len(grns)} GRNs")


if __name__ == "__main__":
    main()

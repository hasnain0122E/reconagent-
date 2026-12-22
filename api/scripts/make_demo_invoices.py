"""Two fresh invoices for the browser demo: a clean one and one priced 10% over its PO.

    uv run python -m scripts.make_demo_invoices <out_dir> [clean_po] [bad_po]

Each run picks a new 3-letter tag: the invoice numbers are new (R-12), the files differ (R-01).
"""

import json
import secrets
import string
import sys
from decimal import Decimal
from pathlib import Path

from scripts.make_sample_invoices import Sample, _draw


def main(out: Path, clean_po: str = "PO-1013", bad_po: str = "PO-1015") -> None:
    out.mkdir(parents=True, exist_ok=True)
    tag = "".join(secrets.choice(string.ascii_uppercase) for _ in range(3))
    demo = {}
    for kind, po, factor in (("clean", clean_po, "1"), ("bad", bad_po, "1.10")):
        sample = Sample(f"{tag}-{kind}", po, price_factor=Decimal(factor))
        path = out / f"demo-{kind}-{tag.lower()}.pdf"
        _draw(sample).save(path)
        demo[kind] = {"file": str(path.resolve()), "number": f"INV-{po[3:]}-{tag}"}
    (out / "demo.json").write_text(json.dumps(demo, indent=2), encoding="utf-8")
    print(json.dumps(demo, indent=2))


if __name__ == "__main__":
    main(Path(sys.argv[1]), *sys.argv[2:4])

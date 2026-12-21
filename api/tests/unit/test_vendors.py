import uuid

import pytest

from app.domain.vendors import match_vendor
from app.schemas.matching import VendorRecord
from tests.unit.builders import invoice

LTD = VendorRecord(id=uuid.UUID(int=1), name="BrightPak Ltd", tax_id="12-3456789")
LIMITED = VendorRecord(id=uuid.UUID(int=2), name="Bright Pak Limited", tax_id="98-7654321")
OAKRIDGE = VendorRecord(id=uuid.UUID(int=3), name="Oakridge Furniture", tax_id=None)
VENDORS = [LTD, LIMITED, OAKRIDGE]


def _match(name=None, tax_id=None, vendors=VENDORS):
    return match_vendor(invoice(vendor_name=name, vendor_tax_id=tax_id), vendors)


def test_r09_tax_id_wins_over_name():
    result = _match("Bright Pak Limited", "12 3456789")
    assert (result.vendor_id, result.method) == (LTD.id, "tax_id")


@pytest.mark.parametrize(
    "name", ["Oakridge Furniture", "OAKRIDGE FURNITURE.", "Oakridge Furnitures"]
)
def test_r09_similar_name_matches(name):
    result = _match(name)
    assert (result.vendor_id, result.method) == (OAKRIDGE.id, "name")
    assert result.score >= 90


def test_r09_similar_vendors_are_kept_apart():
    assert _match("BrightPak Ltd").vendor_id == LTD.id
    assert _match("Bright Pak Limited").vendor_id == LIMITED.id


@pytest.mark.parametrize("name", ["Oakridge Fixtures", "Totally Different Inc", "", None])
def test_r10_no_match_is_unknown(name):
    assert _match(name).vendor_id is None


def test_r10_two_equally_good_vendors_is_unknown():
    twin = OAKRIDGE.model_copy(update={"id": uuid.UUID(int=4)})
    assert _match("Oakridge Furniture", vendors=[OAKRIDGE, twin]).vendor_id is None
    assert _match("Oakridge Furniture", vendors=[]).vendor_id is None


@pytest.mark.parametrize(
    ("status", "blocked"), [("active", False), ("inactive", True), ("on_hold", True)]
)
def test_r11_inactive_or_on_hold_vendor_is_blocked(status, blocked):
    vendor = OAKRIDGE.model_copy(update={"status": status})
    assert _match("Oakridge Furniture", vendors=[vendor]).blocked is blocked

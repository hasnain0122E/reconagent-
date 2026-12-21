import pytest
from sqlalchemy.exc import IntegrityError

from app.models import Invoice, InvoiceFile
from app.models.enums import InvoiceStatus
from scripts.seed import seed_id

VENDOR = seed_id("vendor", "V001")
OTHER_VENDOR = seed_id("vendor", "V002")


async def _add(session, **values) -> Invoice:
    invoice = Invoice(**values)
    session.add(invoice)
    await session.flush()
    return invoice


async def test_r12_same_vendor_and_number_is_rejected(session):
    await _add(session, vendor_id=VENDOR, invoice_number="INV-1")
    with pytest.raises(IntegrityError, match="uq_invoices_vendor_id_invoice_number"):
        await _add(session, vendor_id=VENDOR, invoice_number="INV-1")


async def test_r12_flagged_duplicate_can_still_be_saved(session):
    original = await _add(session, vendor_id=VENDOR, invoice_number="INV-1")
    copy = await _add(session, vendor_id=VENDOR, invoice_number="INV-1", duplicate_of=original.id)
    assert copy.id != original.id


async def test_r12_does_not_apply_to_other_or_unknown_vendors(session):
    for vendor_id in (VENDOR, OTHER_VENDOR, None, None):
        await _add(session, vendor_id=vendor_id, invoice_number="INV-1")


async def test_r02_same_file_hash_is_rejected(session):
    def file(invoice: Invoice) -> InvoiceFile:
        return InvoiceFile(
            invoice_id=invoice.id,
            filename="a.pdf",
            content_type="application/pdf",
            size_bytes=1,
            sha256="ab" * 32,
            data=b"x",
        )

    session.add(file(await _add(session)))
    await session.flush()
    session.add(file(await _add(session)))
    with pytest.raises(IntegrityError, match="uq_invoice_files_sha256"):
        await session.flush()


async def test_status_check_allows_all_12_statuses_only(session):
    assert len(InvoiceStatus) == 12
    for status in InvoiceStatus:
        await _add(session, status=status)
    with pytest.raises(IntegrityError, match="ck_invoices_status"):
        await _add(session, status="APPROVED")

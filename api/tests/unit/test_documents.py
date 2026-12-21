import pymupdf
import pytest

from app.services import documents
from app.services.documents import UnreadableDocument, count_pages, read_document
from app.services.intake import RejectedFile, check_file
from tests.samples import pdf, sample

PDF = "application/pdf"


def _image(width: int, height: int, kind: str = "png") -> bytes:
    return pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, width, height)).tobytes(kind)


def _size(png: bytes) -> tuple[int, int]:
    pixmap = pymupdf.Pixmap(png)
    return pixmap.width, pixmap.height


def test_text_pdf_needs_no_image():
    content = read_document(sample("clean_po1002.pdf"), PDF)
    assert "PO-1002" in content.text
    assert content.images == []


def test_scanned_page_becomes_a_150_dpi_image():
    content = read_document(sample("scanned_po1007.pdf"), PDF)
    assert content.text == ""
    [image] = content.images
    assert _size(image) == (1240, 1755)  # A4 at 150 dpi


def test_mixed_pdf_only_renders_the_page_without_text():
    content = read_document(
        pdf("A page with more than fifty characters of real text on it.", "x"), PDF
    )
    assert (len(content.texts), len(content.images)) == (1, 1)


@pytest.mark.parametrize(("kind", "mime"), [("png", "image/png"), ("jpeg", "image/jpeg")])
def test_images_are_resized_to_2000_pixels(kind, mime):
    assert _size(read_document(_image(3000, 1500, kind), mime).images[0]) == (2000, 1000)


def test_small_image_keeps_its_size():
    assert _size(read_document(_image(300, 200), "image/png").images[0]) == (300, 200)


def test_huge_image_is_refused(monkeypatch):
    monkeypatch.setattr(documents, "MAX_SOURCE_PIXELS", 100)
    with pytest.raises(UnreadableDocument, match="too large"):
        read_document(_image(300, 200), "image/png")


@pytest.mark.parametrize("name", ["encrypted.pdf", "corrupt.pdf"])
def test_r04_unreadable_files(name):
    with pytest.raises(UnreadableDocument):
        count_pages(sample(name), PDF)


async def test_r01_type_comes_from_the_content():
    checked = await check_file("C:\\scans\\in\r\nvoice.exe", sample("clean_po1002.pdf"))
    assert (checked.filename, checked.content_type, checked.page_count) == ("invoice.exe", PDF, 1)


@pytest.mark.parametrize(
    ("name", "data", "message"),
    [
        ("report.pdf", b"PK\x03\x04 this is a docx", "not a PDF, PNG or JPG"),
        ("logo.png", b"<svg onload='x()'/>", "not a PDF, PNG or JPG"),
        ("empty.pdf", b"", "is empty"),
        ("big.pdf", b"%PDF-" + b"0" * (10 * 1024 * 1024), "larger than 10 MB"),
        ("long.pdf", pdf(*["page"] * 21), "has 21 pages"),
    ],
)
async def test_r01_rejected_files(name, data, message):
    with pytest.raises(RejectedFile, match=message):
        await check_file(name, data)


async def test_r01_limits_are_inclusive():
    assert (await check_file("a.pdf", pdf(*["page"] * 20))).page_count == 20

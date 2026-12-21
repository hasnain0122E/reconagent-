"""Turn an uploaded file into text and page images for the model."""

from dataclasses import dataclass, field

import pymupdf

MIN_PAGE_TEXT = 50  # characters; a page with less is treated as a scan
SCAN_DPI = 150
MAX_IMAGE_SIDE = 2000  # pixels
MAX_SOURCE_PIXELS = 60_000_000  # refuse images that would need gigabytes to open

pymupdf.TOOLS.mupdf_display_errors(False)
pymupdf.TOOLS.mupdf_display_warnings(False)


class UnreadableDocument(Exception):
    """Damaged, password-protected or empty (R-04)."""


@dataclass
class DocumentContent:
    texts: list[str] = field(default_factory=list)
    images: list[bytes] = field(default_factory=list)  # PNG, only for pages without text

    @property
    def text(self) -> str:
        return "\n\n".join(self.texts)


def _open(data: bytes, content_type: str) -> pymupdf.Document:
    try:
        document = pymupdf.open(stream=data, filetype=content_type.split("/")[1])
        if document.needs_pass or document.page_count == 0:
            raise UnreadableDocument("The file is password-protected or empty")
        document.load_page(0)
    except UnreadableDocument:
        raise
    except Exception as exc:
        raise UnreadableDocument("The file is damaged and cannot be opened") from exc
    return document


def count_pages(data: bytes, content_type: str) -> int:
    with _open(data, content_type) as document:
        return document.page_count


def _image_scale(page: pymupdf.Page) -> float:
    """Pages are measured in points, so an image needs a factor to keep its own pixels."""
    [image] = page.get_image_info()
    if image["width"] * image["height"] > MAX_SOURCE_PIXELS:
        raise UnreadableDocument("The image is too large")
    # An EXIF rotation can swap the sides, so compare the long ones.
    longest = max(image["width"], image["height"])
    return longest / max(page.rect.width, page.rect.height)


def _render(page: pymupdf.Page, scale: float) -> bytes:
    longest = max(page.rect.width, page.rect.height)
    scale = min(scale, MAX_IMAGE_SIDE / longest)
    pixmap = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False)
    return pixmap.tobytes("png")


def read_document(data: bytes, content_type: str) -> DocumentContent:
    """Text where the PDF has it, a picture of the page where it does not."""
    content = DocumentContent()
    is_pdf = content_type == "application/pdf"
    with _open(data, content_type) as document:
        try:
            for page in document:
                text = page.get_text().strip() if is_pdf else ""
                if len(text) >= MIN_PAGE_TEXT:
                    content.texts.append(text)
                    continue
                scale = SCAN_DPI / 72 if is_pdf else _image_scale(page)
                content.images.append(_render(page, scale))
        except UnreadableDocument:
            raise
        except Exception as exc:
            raise UnreadableDocument("A page of the file is damaged") from exc
    return content

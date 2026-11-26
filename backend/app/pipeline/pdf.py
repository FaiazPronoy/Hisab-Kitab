import io

import pymupdf
from PIL import Image

from app.pipeline.ingest import IngestError

MIN_CHARS = 40
MIN_GOOD_RATIO = 0.85
MAX_IMAGE_COVER = 0.85


def open_pdf(path) -> pymupdf.Document:
    try:
        doc = pymupdf.open(path)
    except Exception:
        raise IngestError("CORRUPT_FILE", "The PDF is damaged and cannot be opened.")
    if doc.needs_pass and not doc.authenticate(""):
        raise IngestError("ENCRYPTED_PDF", "The PDF is password protected.")
    if doc.page_count == 0:
        raise IngestError("EMPTY_PDF", "The PDF has no pages.")
    return doc


def classify_page(page: pymupdf.Page) -> tuple[str, str, list]:
    """Decide per page whether the text layer can be trusted.
    Returns (source, reason, raw words)."""
    words = page.get_text("words")
    text = "".join(w[4] for w in words)
    real = sum(ch.isalnum() for ch in text)
    if real < MIN_CHARS:
        return "ocr", f"few_chars:{real}", words
    good = sum(ch.isalnum() or ch in ".,:;/-$%()#@&'\"€£" for ch in text)
    ratio = good / max(len(text), 1)
    if ratio < MIN_GOOD_RATIO or "�" in text:
        return "ocr", f"garbled:{ratio:.2f}", words
    area = abs(page.rect)
    covered = 0.0
    for info in page.get_image_info():
        r = pymupdf.Rect(info["bbox"]) & page.rect
        covered = max(covered, abs(r) / area if area else 0)
    if covered > MAX_IMAGE_COVER:
        return "ocr", f"image_cover:{covered:.2f}", words
    return "text_layer", "text_ok", words


def hidden_text(page: pymupdf.Page) -> list[str]:
    """Text in the layer that a person reading the page cannot see: white on
    the page, or smaller than 4 points. A model reading the text layer still
    sees it, so it is kept apart and the invoice goes to review."""
    out = []
    for block in page.get_text("dict").get("blocks", []):
        for line in block.get("lines", []):
            for span in line.get("spans", []):
                t = span.get("text", "").strip()
                if sum(ch.isalpha() for ch in t) >= 3 and (span.get("color") == 0xFFFFFF or span.get("size", 10) < 4):
                    out.append(t[:300])
    return out


def metadata_text(doc: pymupdf.Document) -> str:
    m = doc.metadata or {}
    return " ".join(str(m.get(k) or "") for k in ("title", "subject", "keywords", "author", "creator", "producer")).strip()[:2000]


def text_words(page: pymupdf.Page, raw) -> list[dict]:
    w, h = page.rect.width, page.rect.height
    return [{"t": x[4], "x0": x[0] / w, "y0": x[1] / h, "x1": x[2] / w, "y1": x[3] / h, "c": 1.0}
            for x in raw if x[4].strip()]


def render(page: pymupdf.Page, dpi: int, max_pixels: int) -> Image.Image:
    zoom = dpi / 72
    px = page.rect.width * zoom * page.rect.height * zoom
    if px > max_pixels:
        zoom *= (max_pixels / px) ** 0.5
    pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
    return Image.open(io.BytesIO(pix.tobytes("png"))).convert("RGB")

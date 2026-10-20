"""Document parsing: per-file status, layout-aware reading order, visibility filtering.

Lessons embodied (from research): formatting failures corrupt ORDER more often than
they delete words; columns/tables break naive parsers; hidden-text injection rides the
text layer. Mitigations here are LAYERED and PARTIAL - see LIMIT notes, never claim
elimination."""
import hashlib
import re
from dataclasses import dataclass

PARSER_VERSION = "parse-1"


@dataclass
class ParsedFile:
    name: str
    status: str  # ok | unsupported_format | parse_failed | low_quality
    text: str = ""
    hidden_spans_dropped: int = 0
    error: str = ""
    content_hash: str = ""


def parse_bytes(name: str, data: bytes) -> ParsedFile:
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    raw_hash = hashlib.sha256(data).hexdigest()[:16]
    if ext == "txt":
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            return ParsedFile(name, "parse_failed", error="not valid UTF-8", content_hash=raw_hash)
        return _quality_gate(name, text, 0, raw_hash)
    if ext == "pdf":
        return _parse_pdf(name, data, raw_hash)
    # docx deliberately out of prototype parse scope: named failure, never silent skip
    return ParsedFile(name, "unsupported_format",
                      error=f".{ext} not parsed by prototype (scope: pdf, txt)",
                      content_hash=raw_hash)


def _is_visible(span) -> bool:
    """Layer-1 hidden-text mitigation: drop spans colored ~white on a white page.
    LIMIT: OCR output carries no color signal, colored backgrounds defeat this,
    and renderers differ. This shrinks the attack surface; it cannot eliminate it."""
    color = span.get("color", 0)
    r, g, b = (color >> 16) & 255, (color >> 8) & 255, color & 255
    return not (r > 240 and g > 240 and b > 240)


def _parse_pdf(name: str, data: bytes, raw_hash: str) -> ParsedFile:
    import pymupdf
    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception as e:
        return ParsedFile(name, "parse_failed", error=str(e)[:120], content_hash=raw_hash)
    lines, dropped = [], 0
    for page in doc:
        spans = []
        for block in page.get_text("dict").get("blocks", []):
            for line in block.get("lines", []):
                for span in line.get("spans", []):
                    t = span.get("text", "").strip()
                    if not t:
                        continue
                    if _is_visible(span):
                        spans.append((span["bbox"], t))
                    else:
                        dropped += 1
        width = page.rect.width

        def order(item):
            (x0, y0, _x1, _y1), _t = item
            column = 0 if x0 < width / 2 else 1  # simple two-column reconstruction
            return (column, round(y0, 1))

        spans.sort(key=order)
        lines.extend(t for _, t in spans)
    doc.close()
    return _quality_gate(name, "\n".join(lines), dropped, raw_hash)


def _quality_gate(name: str, text: str, dropped: int, raw_hash: str) -> ParsedFile:
    words = re.findall(r"[A-Za-z]{2,}", text)
    if len(words) < 10:
        return ParsedFile(name, "low_quality", text=text, hidden_spans_dropped=dropped,
                          error="too little extractable text (scanned image? OCR is outside prototype scope)",
                          content_hash=raw_hash)
    return ParsedFile(name, "ok", text=text, hidden_spans_dropped=dropped, content_hash=raw_hash)

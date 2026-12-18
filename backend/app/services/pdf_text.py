"""Bounded text extraction for PDFs published by approved sources.

Ruled tables are read cell by cell from the lines drawn in the document, one output
line per record, so a wrapped name can never slide into the next person's row. Other
pages use layout text. Documents over the limits are rejected whole, and a page
without a text layer (for example a scan) is marked so the reviewer sees the gap.
Only rotated background text, such as a watermark, is left out of table pages.
"""
import io
import logging
import re
import time
from urllib.parse import unquote, urlsplit

PDF_MEDIA_TYPE = "application/pdf"
MAX_PAGES = 150
MAX_TEXT_CHARS = 1_000_000
MAX_SECONDS = 60
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")
_UUID_PREFIX = re.compile(r"^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}[-_ ]*", re.IGNORECASE)

logging.getLogger("pypdf").setLevel(logging.ERROR)


class PdfRejected(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _clean(text: str) -> str:
    lines = (re.sub(r"\s+", " ", _CONTROL.sub(" ", line)).strip() for line in text.splitlines())
    return "\n".join(line for line in lines if line)


_PERSONAL_COLUMNS = re.compile(
    r"\b(?:age|gender|sex|pwd|disability|date of birth|dob|phone|telephone|gsm|e-?mail|address|nin|vin)\b", re.I)


def lists_people(text: str) -> bool:
    """True for a table of named individuals with personal attributes, such as a
    candidate list. The hackathon rules forbid scraping personal data, so these
    are never stored, even when the publisher has made them public."""
    lines = text.splitlines()
    return any(re.search(r"\bnames?\b", line, re.I) and _PERSONAL_COLUMNS.search(line)
               and ("|" in line or re.search(r"\S {2,}\S", line)) for line in lines)


def _join(words: list[str]) -> str:
    """Join words, closing up a hyphenated break such as "Vice-" + "Presidential"."""
    return re.sub(r"(?<=[^\W\d_]-) ", "", " ".join(words))


def _lines(words: list[tuple[float, float, str]]) -> list[str]:
    """Words (x, y, text) as text lines, top to bottom."""
    lines: list[tuple[float, list[tuple[float, str]]]] = []
    for x, y, text in sorted(words, key=lambda w: (-w[1], w[0])):
        if lines and abs(lines[-1][0] - y) <= 2.5:
            lines[-1][1].append((x, text))
        else:
            lines.append((y, [(x, text)]))
    return [_join([text for _, text in sorted(line)]) for _, line in lines]


def _read_page(page):
    """Upright words, share of rotated text, and drawn horizontal/vertical segments."""
    from pypdf.generic import NumberObject

    words: list[tuple[float, float, str]] = []
    horizontal: list[tuple[float, float, float]] = []
    vertical: list[float] = []
    rotated = 0
    pen = None

    def point(x, y, cm):
        return cm[0] * x + cm[2] * y + cm[4], cm[1] * x + cm[3] * y + cm[5]

    def segment(start, end):
        (x0, y0), (x1, y1) = start, end
        if abs(y0 - y1) < 1.5 <= abs(x0 - x1):
            horizontal.append(((y0 + y1) / 2, min(x0, x1), max(x0, x1)))
        elif abs(x0 - x1) < 1.5 <= abs(y0 - y1):
            vertical.append((x0 + x1) / 2)

    def on_operator(operator, operands, cm, _tm):
        nonlocal pen
        if operator == b"TJ":
            # Positive offsets tighten a letter pair ("Ya"); pypdf would read a wide one as a space.
            for index, item in enumerate(operands[0]):
                if isinstance(item, (int, float)) and item > 0:
                    operands[0][index] = NumberObject(0)
        elif operator == b"m":
            pen = point(float(operands[0]), float(operands[1]), cm)
        elif operator == b"l":
            target = point(float(operands[0]), float(operands[1]), cm)
            if pen is not None:
                segment(pen, target)
            pen = target
        elif operator == b"re":
            x, y, w, h = map(float, operands)
            corners = [point(*c, cm) for c in ((x, y), (x + w, y), (x + w, y + h), (x, y + h))]
            for index in range(4):
                segment(corners[index], corners[(index + 1) % 4])

    def on_text(text, cm, tm, _font, _size):
        nonlocal rotated
        text = re.sub(r"\s+", " ", _CONTROL.sub(" ", text)).strip()
        if not text:
            return
        if abs(tm[0] * cm[1] + tm[1] * cm[3]) > 0.05 * (abs(tm[0] * cm[0] + tm[1] * cm[2]) or 1):
            rotated += len(text)
            return
        words.append((*point(tm[4], tm[5], cm), text))

    page.extract_text(visitor_operand_before=on_operator, visitor_text=on_text)
    return words, rotated, horizontal, vertical


def _merge(values: list[float]) -> list[float]:
    merged: list[float] = []
    for value in sorted(values):
        if not merged or value - merged[-1] > 2:
            merged.append(value)
    return merged


def _spans(segments: list[tuple[float, float]], left: float, right: float) -> bool:
    reach = left + 2
    for start, end in sorted(segments):
        if start <= reach:
            reach = max(reach, end + 2)
    return reach >= right


def _table_text(page) -> str | None:
    """One ruled table as " | " separated records; None when the page has no clear grid."""
    words, rotated, horizontal, vertical = _read_page(page)
    columns = _merge(vertical)
    if len(columns) < 3 or not words or rotated > sum(len(w[2]) for w in words) / 5:
        return None
    left, right = columns[0], columns[-1]
    rules = [y for y in _merge([h[0] for h in horizontal])
             if _spans([(a, b) for at, a, b in horizontal if abs(at - y) <= 2], left, right)][::-1]
    if len(rules) < 3:
        return None
    inside = [w for w in words if rules[-1] < w[1] < rules[0]]
    if any(not left - 1 <= w[0] < right for w in inside):
        return None
    output = _lines([w for w in words if w[1] >= rules[0]])
    for top, bottom in zip(rules, rules[1:]):
        cells = []
        for start, end in zip(columns, columns[1:]):
            # Short rules drawn inside a cell separate the people stacked in it.
            cuts = _merge([y for y, a, b in horizontal if bottom + 2 < y < top - 2 and a >= start - 2 and b <= end + 2])
            edges = [top, *cuts[::-1], bottom]
            held = [w for w in inside if start - 1 <= w[0] < end - 1 and bottom < w[1] < top]
            cells.append([_join(_lines([w for w in held if low < w[1] <= high])) for high, low in zip(edges, edges[1:])])
        stacked = max(map(len, cells))
        if all(len(cell) in (1, stacked) for cell in cells):
            records = [[cell[min(i, len(cell) - 1)] for cell in cells] for i in range(stacked)]
        else:  # unequal stacks: keep the row whole rather than guess who belongs together
            records = [[" / ".join(filter(None, cell)) for cell in cells]]
        output += [" | ".join(record) for record in records if any(record)]
    return "\n".join(output + _lines([w for w in words if w[1] <= rules[-1]]))


def extract_pdf_text(body: bytes) -> str:
    """Page text with line breaks kept; empty when no page has a text layer."""
    from pypdf import PdfReader

    if not body.lstrip()[:5] == b"%PDF-":
        raise PdfRejected("PDF_UNREADABLE", "response is not a PDF file")
    started = time.monotonic()
    try:
        reader = PdfReader(io.BytesIO(body))
        if reader.is_encrypted and not reader.decrypt(""):
            raise PdfRejected("PDF_UNREADABLE", "PDF is password protected")
        count = len(reader.pages)
        if count > MAX_PAGES:
            raise PdfRejected("PDF_TOO_LONG", f"PDF has more than {MAX_PAGES} pages")
        pages, total = [], 0
        for page in reader.pages:
            text = _clean(_table_text(page) or page.extract_text(extraction_mode="layout") or "")
            total += len(text)
            if total > MAX_TEXT_CHARS or time.monotonic() - started > MAX_SECONDS:
                raise PdfRejected("PDF_TOO_LONG", "PDF exceeds the extraction limits")
            pages.append(text)
    except PdfRejected:
        raise
    except Exception as exc:  # pypdf raises many types on malformed input
        raise PdfRejected("PDF_UNREADABLE", f"PDF could not be read ({type(exc).__name__})") from exc
    if not any(pages):
        return ""
    return "\n".join(text or f"[Page {number}: no readable text]" for number, text in enumerate(pages, 1))


def pdf_title(url: str, text: str) -> str | None:
    """Readable title from the file name, else the first line of text.

    Embedded PDF titles are usually tool defaults, and list headings often omit the
    state that only the file name carries.
    """
    name = unquote(urlsplit(url).path.rsplit("/", 1)[-1])
    name = _UUID_PREFIX.sub("", re.sub(r"\.pdf$", "", name, flags=re.IGNORECASE))
    words = re.sub(r"[\s_\-+]+", " ", _CONTROL.sub(" ", name)).strip()
    if len(re.findall(r"[^\W\d_]{3,}", words)) >= 2:
        return (words.title() if words == words.lower() else words)[:500]
    return (text.split("\n", 1)[0].strip()[:500]) or None

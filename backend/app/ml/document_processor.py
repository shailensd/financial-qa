"""
Document parsing and chunking for user-uploaded filings.

Supports PDF, HTML/HTM (e.g. SEC EDGAR downloads) and plain text/markdown.
Large documents such as S-1/F-1 IPO prospectuses are handled page by page;
section headings ("RISK FACTORS", "USE OF PROCEEDS", "Item 7. ...") are
tracked so every chunk carries a section label and a page number.
"""

import io
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, List, Optional, Tuple

from app.config import settings


SUPPORTED_EXTENSIONS = {".pdf", ".html", ".htm", ".txt", ".md"}

# Characters per "page" for formats without real pages (HTML/TXT).
_CHARS_PER_PAGE = 3000

# Well-known headings in prospectuses and periodic reports.
_KNOWN_HEADINGS = [
    "prospectus summary", "summary", "the offering", "risk factors", "use of proceeds",
    "dividend policy", "capitalization", "dilution", "selected financial data",
    "selected consolidated financial data", "summary consolidated financial data",
    "management's discussion and analysis", "business", "management",
    "executive compensation", "certain relationships and related party transactions",
    "principal stockholders", "principal and selling stockholders", "description of capital stock",
    "shares eligible for future sale", "underwriting", "legal matters", "experts",
    "index to financial statements", "index to consolidated financial statements",
    "notes to consolidated financial statements", "quantitative and qualitative disclosures about market risk",
    "legal proceedings", "properties", "market for registrant's common equity",
    "financial statements and supplementary data", "controls and procedures",
]
_ITEM_RE = re.compile(r"^\s*item\s+\d+[a-z]?\s*[\.:\-–—]?\s*(.{0,90})$", re.IGNORECASE)


class UnsupportedDocumentError(ValueError):
    pass


@dataclass
class ChunkData:
    chunk_text: str
    section_label: str
    chunk_index: int
    page_number: int


@dataclass
class ParsedDocument:
    pages: List[str]

    @property
    def page_count(self) -> int:
        return len(self.pages)

    @property
    def char_count(self) -> int:
        return sum(len(p) for p in self.pages)


# ----------------------------------------------------------------------------
# Parsing
# ----------------------------------------------------------------------------

def parse_bytes(data: bytes, filename: str) -> ParsedDocument:
    """Extract per-page text from an uploaded file."""
    ext = Path(filename).suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        raise UnsupportedDocumentError(
            f"Unsupported file type '{ext or filename}'. Supported: {', '.join(sorted(SUPPORTED_EXTENSIONS))}"
        )

    if ext == ".pdf":
        pages = _parse_pdf(data)
    elif ext in (".html", ".htm"):
        pages = _paginate(_html_to_text(data.decode("utf-8", errors="ignore")))
    else:
        pages = _paginate(data.decode("utf-8", errors="ignore"))

    pages = [_normalize_whitespace(p) for p in pages]
    if not any(p.strip() for p in pages):
        raise UnsupportedDocumentError(
            "No text could be extracted. Scanned/image-only PDFs need OCR before upload."
        )
    return ParsedDocument(pages=pages)


def _parse_pdf(data: bytes) -> List[str]:
    from pypdf import PdfReader

    try:
        reader = PdfReader(io.BytesIO(data))
    except Exception as e:  # pypdf raises a variety of errors for broken files
        raise UnsupportedDocumentError(f"Could not read PDF: {e}") from e
    if reader.is_encrypted:
        try:
            reader.decrypt("")
        except Exception as e:
            raise UnsupportedDocumentError("PDF is password-protected") from e
    pages = []
    for page in reader.pages:
        try:
            pages.append(page.extract_text() or "")
        except Exception:
            pages.append("")
    return pages


def _html_to_text(html: str) -> str:
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "lxml")
    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()
    # Keep block structure so headings land on their own lines.
    return soup.get_text(separator="\n")


def _paginate(text: str) -> List[str]:
    """Split page-less text into ~3000-char pages on line boundaries."""
    pages, current, size = [], [], 0
    for line in text.splitlines():
        current.append(line)
        size += len(line) + 1
        if size >= _CHARS_PER_PAGE:
            pages.append("\n".join(current))
            current, size = [], 0
    if current:
        pages.append("\n".join(current))
    return pages or [""]


def _normalize_whitespace(text: str) -> str:
    text = text.replace("\xa0", " ")
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.splitlines()]
    # collapse runs of blank lines
    out, blank = [], False
    for line in lines:
        if not line:
            if not blank:
                out.append("")
            blank = True
        else:
            out.append(line)
            blank = False
    return "\n".join(out).strip()


# ----------------------------------------------------------------------------
# Section detection
# ----------------------------------------------------------------------------

_SMALL_WORDS = {"a", "an", "and", "as", "at", "by", "for", "in", "of", "on", "or", "the", "to", "with"}


def _heading_case(text: str) -> str:
    """Title-case an ALL-CAPS heading: "MANAGEMENT'S DISCUSSION OF RISK" -> "Management's Discussion of Risk"."""
    words = text.lower().split()
    return " ".join(
        w if i and w in _SMALL_WORDS else w[:1].upper() + w[1:]
        for i, w in enumerate(words)
    )


def detect_heading(line: str) -> Optional[str]:
    """Return a section label if `line` looks like a section heading."""
    stripped = line.strip().strip(".:").strip()
    if not stripped or len(stripped) > 100:
        return None

    m = _ITEM_RE.match(stripped)
    if m:
        return stripped[:100]

    lowered = stripped.lower().replace("’", "'")
    if lowered in _KNOWN_HEADINGS:
        return _heading_case(stripped) if stripped.isupper() else stripped

    # Short ALL-CAPS lines are usually headings in prospectuses.
    letters = [c for c in stripped if c.isalpha()]
    if (
        len(letters) >= 6
        and stripped.isupper()
        and len(stripped.split()) <= 10
        and not re.search(r"\d{3,}", stripped)  # skip table rows full of numbers
    ):
        return _heading_case(stripped)
    return None


# ----------------------------------------------------------------------------
# Chunking
# ----------------------------------------------------------------------------

def _iter_words(pages: List[str]) -> Iterable[Tuple[str, int, str]]:
    """Yield (word, page_number, section_label) across the whole document."""
    section = "Front Matter"
    for page_no, page in enumerate(pages, start=1):
        for line in page.splitlines():
            heading = detect_heading(line)
            if heading:
                section = heading
            for word in line.split():
                yield word, page_no, section


def chunk_document(
    parsed: ParsedDocument,
    chunk_size: Optional[int] = None,
    overlap: Optional[int] = None,
) -> List[ChunkData]:
    """
    Sliding-window chunking that never crosses a section boundary.

    Each chunk is prefixed with its section label so both keyword and dense
    search can match on it (e.g. "Risk Factors").
    """
    chunk_size = chunk_size or (settings.chunk_size if settings else 400)
    overlap = overlap if overlap is not None else (settings.chunk_overlap if settings else 80)
    if overlap >= chunk_size:
        raise ValueError("chunk_overlap must be smaller than chunk_size")
    step = chunk_size - overlap

    # Group words by section run.
    runs: List[Tuple[str, List[Tuple[str, int]]]] = []
    for word, page, section in _iter_words(parsed.pages):
        if not runs or runs[-1][0] != section:
            runs.append((section, []))
        runs[-1][1].append((word, page))

    chunks: List[ChunkData] = []
    for section, words in runs:
        if len(words) < 5 and chunks:
            continue  # stray heading-only runs
        start = 0
        while start < len(words):
            window = words[start:start + chunk_size]
            text = " ".join(w for w, _ in window)
            chunks.append(ChunkData(
                chunk_text=f"[{section}] {text}",
                section_label=section,
                chunk_index=len(chunks),
                page_number=window[0][1],
            ))
            if start + chunk_size >= len(words):
                break
            start += step
    return chunks

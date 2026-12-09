import pytest

from app.ml.document_processor import (
    ParsedDocument,
    UnsupportedDocumentError,
    chunk_document,
    detect_heading,
    parse_bytes,
)
from tests.conftest import SAMPLE_FILING


def _minimal_pdf(pages):
    """Build a tiny valid PDF with one line of text per page (no external tools needed)."""
    objects = []
    kids = []
    n_pages = len(pages)
    # object numbers: 1 catalog, 2 pages, 3 font, then (page, content) pairs
    for i, text in enumerate(pages):
        page_num = 4 + 2 * i
        kids.append(f"{page_num} 0 R")
    objects.append("<< /Type /Catalog /Pages 2 0 R >>")
    objects.append(f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {n_pages} >>")
    objects.append("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    for i, text in enumerate(pages):
        content_num = 5 + 2 * i
        stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET"
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Resources << /Font << /F1 3 0 R >> >> /Contents {content_num} 0 R >>"
        )
        objects.append(f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream")
    out = b"%PDF-1.4\n"
    offsets = []
    for num, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{num} 0 obj\n{body}\nendobj\n".encode()
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF".encode()
    return out


def test_parse_pdf_pages():
    parsed = parse_bytes(_minimal_pdf(["RISK FACTORS", "Revenue was 42 million"]), "s1.pdf")
    assert parsed.page_count == 2
    assert "RISK FACTORS" in parsed.pages[0]
    assert "42 million" in parsed.pages[1]


def test_parse_html_strips_scripts_and_keeps_lines():
    html = b"<html><script>var x=1</script><body><h2>USE OF PROCEEDS</h2><p>We will use the proceeds for R&amp;D.</p></body></html>"
    parsed = parse_bytes(html, "filing.htm")
    text = "\n".join(parsed.pages)
    assert "var x" not in text
    assert "USE OF PROCEEDS" in text.splitlines()
    assert "R&D" in text


def test_parse_txt_paginates_long_text():
    parsed = parse_bytes(("word " * 20 + "\n").encode() * 200, "notes.txt")
    assert parsed.page_count > 1


@pytest.mark.parametrize("name,data", [
    ("deck.pptx", b"x"),
    ("scan.pdf", b"not a pdf"),
    ("empty.txt", b"   \n  "),
])
def test_rejects_unsupported_or_empty(name, data):
    with pytest.raises(UnsupportedDocumentError):
        parse_bytes(data, name)


@pytest.mark.parametrize("line,expected", [
    ("RISK FACTORS", "Risk Factors"),
    ("Use of Proceeds", "Use of Proceeds"),
    ("Item 7. Management's Discussion and Analysis", "Item 7. Management's Discussion and Analysis"),
    ("MANAGEMENT'S DISCUSSION AND ANALYSIS OF FINANCIAL CONDITION", "Management's Discussion and Analysis of Financial Condition"),
    ("Revenue was $142.6 million in 2024 compared to the prior year.", None),
    ("TOTAL 142,600 98,400 61,700", None),
    ("", None),
])
def test_detect_heading(line, expected):
    assert detect_heading(line) == expected


def test_chunks_carry_sections_and_pages_and_never_cross_sections():
    parsed = parse_bytes(SAMPLE_FILING.encode(), "s1.txt")
    chunks = chunk_document(parsed, chunk_size=40, overlap=10)
    sections = {c.section_label for c in chunks}
    assert {"Risk Factors", "Use of Proceeds", "The Offering"} <= sections
    risk = [c for c in chunks if c.section_label == "Risk Factors"]
    assert all(c.chunk_text.startswith("[Risk Factors]") for c in risk)
    assert "Use of proceeds" not in " ".join(c.chunk_text for c in risk).lower().replace("[use of proceeds]", "")
    assert [c.chunk_index for c in chunks] == list(range(len(chunks)))
    assert all(c.page_number >= 1 for c in chunks)


def test_sliding_window_overlap():
    words = " ".join(f"w{i}" for i in range(100))
    chunks = chunk_document(ParsedDocument(pages=[words]), chunk_size=40, overlap=10)
    first = chunks[0].chunk_text.split("] ", 1)[1].split()
    second = chunks[1].chunk_text.split("] ", 1)[1].split()
    assert first[-10:] == second[:10]
    assert chunks[-1].chunk_text.endswith("w99")


def test_overlap_must_be_smaller_than_size():
    with pytest.raises(ValueError):
        chunk_document(ParsedDocument(pages=["a b c"]), chunk_size=10, overlap=10)


def test_heading_case_keeps_apostrophes_and_small_words():
    assert detect_heading("MANAGEMENT'S DISCUSSION AND ANALYSIS OF FINANCIAL CONDITION") == (
        "Management's Discussion and Analysis of Financial Condition"
    )
    assert detect_heading("USE OF PROCEEDS") == "Use of Proceeds"

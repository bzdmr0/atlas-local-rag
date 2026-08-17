from __future__ import annotations

from io import BytesIO

import pytest
from docx import Document

from app.document_parser import DocumentParsingError, extract_text


def build_minimal_pdf(text: str) -> bytes:
    stream = f"BT /F1 12 Tf 72 72 Td ({text}) Tj ET".encode("ascii")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 144] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length " + str(len(stream)).encode("ascii") + b" >>\nstream\n" + stream + b"\nendstream",
    ]
    pdf = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for number, obj in enumerate(objects, start=1):
        offsets.append(len(pdf))
        pdf.extend(f"{number} 0 obj\n".encode("ascii") + obj + b"\nendobj\n")
    xref_offset = len(pdf)
    pdf.extend(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    pdf.extend(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        pdf.extend(f"{offset:010d} 00000 n \n".encode("ascii"))
    pdf.extend(
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_offset}\n%%EOF\n".encode("ascii")
    )
    return bytes(pdf)


def test_extracts_utf8_text() -> None:
    assert extract_text("notlar.txt", "Türkçe içerik".encode()) == "Türkçe içerik"


def test_extracts_text_from_pdf() -> None:
    assert "Atlas PDF test" in extract_text("notlar.pdf", build_minimal_pdf("Atlas PDF test"))


def test_extracts_paragraphs_and_tables_from_docx() -> None:
    document = Document()
    document.add_paragraph("Atlas Word metni")
    table = document.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "Alan"
    table.cell(0, 1).text = "Değer"
    buffer = BytesIO()
    document.save(buffer)

    text = extract_text("notlar.docx", buffer.getvalue())

    assert "Atlas Word metni" in text
    assert "Alan | Değer" in text


def test_rejects_legacy_doc_format() -> None:
    with pytest.raises(DocumentParsingError, match="Desteklenen"):
        extract_text("eski.doc", b"legacy word")

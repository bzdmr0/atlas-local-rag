from __future__ import annotations

from io import BytesIO
from pathlib import Path

from docx import Document
from docx.opc.exceptions import PackageNotFoundError
from pypdf import PdfReader
from pypdf.errors import PdfReadError

SUPPORTED_EXTENSIONS = {".txt", ".md", ".pdf", ".docx"}


class DocumentParsingError(ValueError):
    """Raised when an uploaded document cannot be converted to plain text."""


def extract_text(filename: str, content: bytes) -> str:
    extension = Path(filename).suffix.lower()
    if extension not in SUPPORTED_EXTENSIONS:
        supported = ", ".join(sorted(SUPPORTED_EXTENSIONS))
        raise DocumentParsingError(f"Desteklenen dosya türleri: {supported}")

    if extension in {".txt", ".md"}:
        text = content.decode("utf-8-sig", errors="replace")
    elif extension == ".pdf":
        text = _extract_pdf_text(content)
    else:
        text = _extract_docx_text(content)

    normalized_text = "\n".join(line.strip() for line in text.splitlines() if line.strip())
    if not normalized_text:
        raise DocumentParsingError(
            "Dokümandan okunabilir metin çıkarılamadı. Taranmış PDF'ler için OCR desteği henüz yok."
        )
    return normalized_text


def _extract_pdf_text(content: bytes) -> str:
    try:
        reader = PdfReader(BytesIO(content))
        if reader.is_encrypted:
            raise DocumentParsingError("Şifreli PDF dosyaları desteklenmiyor.")
        return "\n".join(page.extract_text() or "" for page in reader.pages)
    except DocumentParsingError:
        raise
    except (PdfReadError, ValueError, TypeError) as error:
        raise DocumentParsingError("PDF dosyası okunamadı veya geçerli değil.") from error


def _extract_docx_text(content: bytes) -> str:
    try:
        document = Document(BytesIO(content))
    except (PackageNotFoundError, ValueError, KeyError) as error:
        raise DocumentParsingError("Word dosyası okunamadı veya geçerli bir .docx değil.") from error

    paragraphs = [paragraph.text for paragraph in document.paragraphs if paragraph.text.strip()]
    table_rows = [
        " | ".join(cell.text.strip() for cell in row.cells)
        for table in document.tables
        for row in table.rows
        if any(cell.text.strip() for cell in row.cells)
    ]
    return "\n".join([*paragraphs, *table_rows])


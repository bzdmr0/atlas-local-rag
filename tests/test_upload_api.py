from __future__ import annotations

from io import BytesIO

from docx import Document
from fastapi.testclient import TestClient

import app.main as main
from tests.test_document_parser import build_minimal_pdf


def build_docx(text: str) -> bytes:
    document = Document()
    document.add_paragraph(text)
    buffer = BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def test_uploads_pdf_and_docx(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(main, "DB_PATH", tmp_path / "test.db")
    monkeypatch.setattr(main, "embed_texts", lambda texts: [[1.0, 0.0] for _ in texts])
    main.initialise_database()

    with TestClient(main.app) as client:
        pdf_response = client.post(
            "/api/documents",
            files={"file": ("kaynak.pdf", build_minimal_pdf("PDF source text"), "application/pdf")},
        )
        docx_response = client.post(
            "/api/documents",
            files={
                "file": (
                    "kaynak.docx",
                    build_docx("Word kaynak metni"),
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                )
            },
        )

    assert pdf_response.status_code == 200
    assert pdf_response.json()["chunks"] == 1
    assert docx_response.status_code == 200
    assert docx_response.json()["chunks"] == 1

    with main.get_connection() as connection:
        filenames = {
            row["filename"]
            for row in connection.execute("SELECT filename FROM chunks").fetchall()
        }
    assert filenames == {"kaynak.pdf", "kaynak.docx"}


def test_rejects_files_larger_than_ten_megabytes(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(main, "DB_PATH", tmp_path / "test.db")
    main.initialise_database()

    with TestClient(main.app) as client:
        response = client.post(
            "/api/documents",
            files={"file": ("large.txt", b"x" * (main.MAX_FILE_SIZE_BYTES + 1), "text/plain")},
        )

    assert response.status_code == 413
    assert response.json()["detail"] == "Dosya en fazla 10 MB olabilir."


def test_reupload_replaces_previous_chunks(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(main, "DB_PATH", tmp_path / "test.db")
    monkeypatch.setattr(main, "embed_texts", lambda texts: [[1.0, 0.0] for _ in texts])
    main.initialise_database()

    with TestClient(main.app) as client:
        first_response = client.post(
            "/api/documents",
            files={"file": ("notes.txt", b"first version", "text/plain")},
        )
        second_response = client.post(
            "/api/documents",
            files={"file": ("notes.txt", b"second version", "text/plain")},
        )

    with main.get_connection() as connection:
        rows = connection.execute(
            "SELECT content FROM chunks WHERE filename = ?",
            ("notes.txt",),
        ).fetchall()

    assert [row["content"] for row in rows] == ["second version"]
    assert first_response.json()["replaced"] is False
    assert second_response.json()["replaced"] is True

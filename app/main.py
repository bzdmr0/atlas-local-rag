from __future__ import annotations

import json
import os
import sqlite3
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from dotenv import load_dotenv
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from sklearn.metrics.pairwise import cosine_similarity

from app.document_parser import DocumentParsingError, extract_text

load_dotenv()

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
DB_PATH = DATA_DIR / "knowledge.db"
STATIC_DIR = ROOT / "static"
MAX_FILE_SIZE_BYTES = 10 * 1024 * 1024
DATA_DIR.mkdir(exist_ok=True)

class QuestionRequest(BaseModel):
    question: str


def get_connection() -> sqlite3.Connection:
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    return connection


def initialise_database() -> None:
    with get_connection() as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS chunks (
                id INTEGER PRIMARY KEY,
                filename TEXT NOT NULL,
                content TEXT NOT NULL,
                embedding TEXT
            )
            """
        )
        columns = {
            row["name"]
            for row in connection.execute("PRAGMA table_info(chunks)").fetchall()
        }
        if "embedding" not in columns:
            connection.execute("ALTER TABLE chunks ADD COLUMN embedding TEXT")
        connection.execute(
            """
            DELETE FROM chunks
            WHERE id NOT IN (
                SELECT MIN(id) FROM chunks GROUP BY filename, content
            )
            """
        )


@asynccontextmanager
async def lifespan(_: FastAPI):
    initialise_database()
    yield


app = FastAPI(title="Atlas Knowledge Assistant", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


def split_into_chunks(text: str, chunk_size: int = 180) -> list[str]:
    words = text.split()
    return [" ".join(words[i : i + chunk_size]) for i in range(0, len(words), chunk_size)]


def call_ollama(endpoint: str, payload: dict[str, object], timeout: int = 120) -> dict[str, object]:
    request = Request(
        f"{os.getenv('OLLAMA_URL', 'http://localhost:11434')}{endpoint}",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode())
    except HTTPError as error:
        if endpoint == "/api/embed":
            detail = "Embedding modeli hazır değil. Terminalde 'ollama pull embeddinggemma' çalıştırın."
        else:
            detail = "Ollama model isteğini tamamlayamadı."
        raise HTTPException(status_code=503, detail=detail) from error
    except (URLError, TimeoutError) as error:
        raise HTTPException(
            status_code=503,
            detail="Ollama çalışmıyor veya zaman aşımına uğradı.",
        ) from error


def embed_texts(texts: list[str]) -> list[list[float]]:
    result = call_ollama(
        "/api/embed",
        {
            "model": os.getenv("OLLAMA_EMBEDDING_MODEL", "embeddinggemma"),
            "input": texts,
        },
    )
    embeddings = result.get("embeddings")
    if not isinstance(embeddings, list) or len(embeddings) != len(texts):
        raise HTTPException(status_code=503, detail="Ollama geçerli embedding üretemedi.")
    return embeddings


def find_relevant_chunks(question: str, limit: int = 4) -> list[sqlite3.Row]:
    with get_connection() as connection:
        rows = connection.execute("SELECT * FROM chunks ORDER BY id").fetchall()
        if not rows:
            return []

        missing_rows = [row for row in rows if not row["embedding"]]
        if missing_rows:
            missing_embeddings = embed_texts([row["content"] for row in missing_rows])
            connection.executemany(
                "UPDATE chunks SET embedding = ? WHERE id = ?",
                [
                    (json.dumps(embedding), row["id"])
                    for row, embedding in zip(missing_rows, missing_embeddings, strict=True)
                ],
            )
            rows = connection.execute("SELECT * FROM chunks ORDER BY id").fetchall()

    question_embedding = embed_texts([question])[0]
    chunk_embeddings = [json.loads(row["embedding"]) for row in rows]
    scores = cosine_similarity([question_embedding], chunk_embeddings).flatten()
    indexes = scores.argsort()[::-1][:limit]
    return [rows[index] for index in indexes]


def answer_with_ollama(question: str, chunks: list[sqlite3.Row]) -> str:
    context = "\n\n".join(f"[Kaynak: {row['filename']}]\n{row['content']}" for row in chunks)
    prompt = (
        "Sen kaynaklara bağlı çalışan bir bilgi asistanısın. "
        "Yalnızca KAYNAKLAR bölümündeki bilgileri kullan. "
        "Cevap kaynaklarda yoksa bunu söyle, bilgi uydurma. Türkçe cevap ver.\n\n"
        f"KAYNAKLAR:\n{context}\n\nSORU:\n{question}"
    )
    result = call_ollama(
        "/api/generate",
        {
            "model": os.getenv("OLLAMA_MODEL", "qwen3:4b"),
            "prompt": prompt,
            "stream": False,
        },
    )
    response_text = result.get("response")
    if not isinstance(response_text, str):
        raise HTTPException(status_code=503, detail="Ollama geçerli bir cevap üretmedi.")
    return response_text.strip()


@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.post("/api/documents")
async def upload_document(file: UploadFile = File(...)) -> dict[str, int | str | bool]:
    if not file.filename:
        raise HTTPException(status_code=400, detail="Dosya adı eksik.")

    uploaded_content = await file.read(MAX_FILE_SIZE_BYTES + 1)
    if len(uploaded_content) > MAX_FILE_SIZE_BYTES:
        raise HTTPException(status_code=413, detail="Dosya en fazla 10 MB olabilir.")

    try:
        document_text = extract_text(file.filename, uploaded_content)
    except DocumentParsingError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error

    chunks = split_into_chunks(document_text)
    if not chunks:
        raise HTTPException(status_code=400, detail="Doküman boş.")
    embeddings = embed_texts(chunks)
    with get_connection() as connection:
        replaced_existing = connection.execute(
            "SELECT EXISTS(SELECT 1 FROM chunks WHERE filename = ?)",
            (file.filename,),
        ).fetchone()[0]
        connection.execute("DELETE FROM chunks WHERE filename = ?", (file.filename,))
        connection.executemany(
            "INSERT INTO chunks (filename, content, embedding) VALUES (?, ?, ?)",
            [
                (file.filename, chunk, json.dumps(embedding))
                for chunk, embedding in zip(chunks, embeddings, strict=True)
            ],
        )
    return {
        "filename": file.filename,
        "chunks": len(chunks),
        "replaced": bool(replaced_existing),
    }


@app.post("/api/ask")
def ask_question(request: QuestionRequest) -> dict[str, object]:
    question = request.question.strip()
    if not question:
        raise HTTPException(status_code=400, detail="Soru boş olamaz.")
    chunks = find_relevant_chunks(question)
    if not chunks:
        return {"answer": "Bu soruyla ilgili yüklenmiş dokümanlarda bilgi bulamadım.", "sources": []}
    return {"answer": answer_with_ollama(question, chunks), "sources": sorted({row["filename"] for row in chunks})}

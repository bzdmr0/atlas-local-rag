# Atlas — Local Knowledge Assistant

Atlas is a private, source-grounded document assistant that runs entirely on your computer. Upload a document, ask questions in natural language, and receive answers based only on the retrieved document passages.

No paid API, API key, or cloud database is required.

## Features

- Local LLM inference with [Ollama](https://ollama.com)
- Multilingual semantic search with `embeddinggemma`
- Source-grounded answers with filename citations
- PDF, Word (`.docx`), Markdown, and plain-text ingestion
- Local SQLite storage
- Automatic replacement when a file with the same name is uploaded again
- 10 MB upload limit and clear validation errors
- No document content sent to a third-party API

## How it works

```mermaid
flowchart LR
    A["Upload document"] --> B["Extract text"]
    B --> C["Split into chunks"]
    C --> D["Create local embeddings"]
    D --> E["Store in SQLite"]
    F["User question"] --> G["Semantic retrieval"]
    E --> G
    G --> H["Local Qwen3 answer"]
    H --> I["Answer + sources"]
```

The retrieval layer uses vector similarity rather than literal keyword matching. This allows questions such as “What is the main idea of this document?” to retrieve relevant passages even when those exact words do not appear in the source.

## Tech stack

- Python 3.11+
- FastAPI and Uvicorn
- Ollama
- Qwen3 4B for answer generation
- EmbeddingGemma for semantic retrieval
- SQLite
- pypdf and python-docx
- scikit-learn cosine similarity
- Vanilla HTML, CSS, and JavaScript

## Prerequisites

- Python 3.11 or newer
- [Ollama](https://ollama.com/download)
- Enough disk space for the local models (approximately 3.2 GB total)

## Setup

Clone the repository and enter the project directory:

```bash
git clone https://github.com/bzdmr0/atlas-local-rag.git
cd atlas-local-rag
```

Download the local models:

```bash
ollama pull qwen3:4b
ollama pull embeddinggemma
```

Create and activate a Python virtual environment.

Windows PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

macOS/Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Start the application:

```bash
uvicorn app.main:app --reload
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000).

## Supported documents

| Format | Support |
| --- | --- |
| `.txt` | Yes |
| `.md` | Yes |
| Text-based `.pdf` | Yes |
| `.docx` | Yes, including paragraphs and tables |
| Scanned PDF | Not yet — OCR is planned |
| Legacy `.doc` | No |
| Encrypted PDF | No |

## Configuration

The defaults work without a `.env` file. To override them, copy `.env.example` to `.env`:

```env
OLLAMA_URL=http://localhost:11434
OLLAMA_MODEL=qwen3:4b
OLLAMA_EMBEDDING_MODEL=embeddinggemma
```

## Tests

```bash
pytest -q
```

The test suite covers text extraction, PDF and DOCX uploads, upload-size validation, same-name replacement, and semantic retrieval without literal word overlap.

## Current limitations

- Embeddings are stored as JSON in SQLite; a vector database would be more efficient at larger scale.
- Chunking currently uses a fixed word count and does not preserve page numbers.
- The frontend waits for the complete model response instead of streaming tokens.
- Authentication and multi-user document isolation are not implemented.

These constraints are intentional for the MVP: the project keeps the data flow visible and avoids unnecessary infrastructure while leaving clear paths for future development.

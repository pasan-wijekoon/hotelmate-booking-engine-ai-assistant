from __future__ import annotations

import logging
import re
from io import BytesIO
from pathlib import Path
from typing import Any

import chromadb
import httpx
from docx import Document
from pypdf import PdfReader

from backend.config import (
    HOTEL_INFORMATION_VECTOR_DIR,
    OLLAMA_BASE_URL,
    OLLAMA_EMBEDDING_MODEL,
)

logger = logging.getLogger(__name__)

COLLECTION_NAME = "hotel_information"
CHUNK_SIZE = 1200
CHUNK_OVERLAP = 160
EMBEDDING_BATCH_SIZE = 32


def _collection():
    client = chromadb.PersistentClient(path=str(HOTEL_INFORMATION_VECTOR_DIR))
    return client.get_or_create_collection(
        name=COLLECTION_NAME,
        metadata={"hnsw:space": "cosine"},
    )


def _extract_text(file_path: Path) -> str:
    suffix = file_path.suffix.lower()
    content = file_path.read_bytes()
    if suffix == ".pdf":
        text = "\n".join(page.extract_text() or "" for page in PdfReader(BytesIO(content)).pages)
    elif suffix == ".docx":
        document = Document(BytesIO(content))
        text = "\n".join(paragraph.text for paragraph in document.paragraphs)
        for table in document.tables:
            text += "\n" + "\n".join(
                " | ".join(cell.text for cell in row.cells)
                for row in table.rows
            )
    elif suffix in {".txt", ".csv", ".md", ".markdown"}:
        text = content.decode("utf-8-sig")
    else:
        raise ValueError(f"Unsupported source file type: {suffix or 'unknown'}")

    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        raise ValueError("The source file does not contain extractable text.")
    return text


def _chunk_text(text: str) -> list[str]:
    chunks: list[str] = []
    start = 0
    while start < len(text):
        end = min(start + CHUNK_SIZE, len(text))
        if end < len(text):
            boundary = text.rfind(" ", start, end)
            if boundary > start:
                end = boundary
        chunk = text[start:end].strip()
        if chunk:
            chunks.append(chunk)
        if end == len(text):
            break
        start = max(start + 1, end - CHUNK_OVERLAP)
    return chunks


def _embed_texts(texts: list[str]) -> list[list[float]]:
    embeddings: list[list[float]] = []
    try:
        with httpx.Client(timeout=120) as client:
            for start in range(0, len(texts), EMBEDDING_BATCH_SIZE):
                response = client.post(
                    f"{OLLAMA_BASE_URL}/api/embed",
                    json={
                        "model": OLLAMA_EMBEDDING_MODEL,
                        "input": texts[start:start + EMBEDDING_BATCH_SIZE],
                    },
                )
                response.raise_for_status()
                result: Any = response.json()
                batch = result.get("embeddings") if isinstance(result, dict) else None
                if (
                    not isinstance(batch, list)
                    or len(batch) != len(texts[start:start + EMBEDDING_BATCH_SIZE])
                    or not all(
                        isinstance(vector, list)
                        and vector
                        and all(isinstance(value, (int, float)) for value in vector)
                        for vector in batch
                    )
                ):
                    raise RuntimeError("Ollama returned an invalid embedding response.")
                embeddings.extend([[float(value) for value in vector] for vector in batch])
    except (httpx.HTTPError, ValueError) as exc:
        raise RuntimeError(
            f"Could not generate embeddings with Ollama model '{OLLAMA_EMBEDDING_MODEL}'."
        ) from exc
    return embeddings


def _source_filter(hotel_id: int, source_id: str) -> dict[str, Any]:
    return {
        "$and": [
            {"hotel_id": {"$eq": hotel_id}},
            {"source_id": {"$eq": source_id}},
        ]
    }


def index_source(
    file_path: Path,
    hotel_id: int,
    source_id: str,
    source_name: str,
    language: str,
) -> int:
    chunks = _chunk_text(_extract_text(file_path))
    embeddings = _embed_texts(chunks)
    ids = [f"{hotel_id}:{source_id}:{index}" for index in range(len(chunks))]
    metadata = [
        {
            "hotel_id": hotel_id,
            "source_id": source_id,
            "source_name": source_name,
            "language": language,
            "chunk_index": index,
            "embedding_model": OLLAMA_EMBEDDING_MODEL,
        }
        for index in range(len(chunks))
    ]

    collection = _collection()
    source_filter = _source_filter(hotel_id, source_id)
    existing_ids = collection.get(where=source_filter, include=[])["ids"]
    collection.upsert(
        ids=ids,
        documents=chunks,
        embeddings=embeddings,
        metadatas=metadata,
    )
    obsolete_ids = [existing_id for existing_id in existing_ids if existing_id not in ids]
    if obsolete_ids:
        collection.delete(ids=obsolete_ids)
    return len(chunks)


def delete_source_vectors(hotel_id: int, source_id: str) -> None:
    """Delete only the chunks belonging to one hotel information source."""
    collection = _collection()
    source_chunk_ids = collection.get(
        where=_source_filter(hotel_id, source_id),
        include=[],
    ).get("ids", [])
    if source_chunk_ids:
        # Delete by the IDs returned from the exact hotel/source metadata filter.
        # This keeps cleanup scoped to this source and avoids touching other
        # sources' vectors in the shared collection.
        collection.delete(ids=source_chunk_ids)



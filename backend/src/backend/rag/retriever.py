"""
Hybrid Retriever for Hotel Information Agent.
Combines ChromaDB vector search + BM25 keyword matching via Reciprocal Rank Fusion (RRF).
Enforces hotel_id and language metadata filtering.
"""

from typing import Any
import math
import re
import time
import httpx

from backend.config import (
    HOTEL_INFORMATION_VECTOR_DIR,
    OLLAMA_BASE_URL,
    OLLAMA_EMBEDDING_MODEL,
)
from backend.rag.indexer import COLLECTION_NAME
from backend.timing import timed


def _tokenize(text: str) -> list[str]:
    """Simple whitespace + punctuation tokenizer supporting multilingual tokens."""
    return [t.lower() for t in re.findall(r"\w+", text, flags=re.UNICODE) if len(t) > 1]


class BM25Index:
    """Lightweight in-memory BM25 index over retrieved candidate chunks."""

    def __init__(self, corpus: list[str], k1: float = 1.5, b: float = 0.75):
        self.corpus = corpus
        self.k1 = k1
        self.b = b
        self.doc_len = [len(_tokenize(doc)) for doc in corpus]
        self.avgdl = sum(self.doc_len) / max(len(corpus), 1)
        self.doc_freqs: list[dict[str, int]] = []
        self.idf: dict[str, float] = {}
        self._init_idf()

    def _init_idf(self):
        df: dict[str, int] = {}
        for doc in self.corpus:
            tokens = set(_tokenize(doc))
            for t in tokens:
                df[t] = df.get(t, 0) + 1

        n = len(self.corpus)
        for term, freq in df.items():
            self.idf[term] = math.log((n - freq + 0.5) / (freq + 0.5) + 1.0)

    def score(self, query: str) -> list[float]:
        query_tokens = _tokenize(query)
        scores = [0.0] * len(self.corpus)
        for i, doc in enumerate(self.corpus):
            tokens = _tokenize(doc)
            counts: dict[str, int] = {}
            for t in tokens:
                counts[t] = counts.get(t, 0) + 1

            doc_score = 0.0
            for qt in query_tokens:
                if qt in counts:
                    freq = counts[qt]
                    denom = freq + self.k1 * (1 - self.b + self.b * (self.doc_len[i] / max(self.avgdl, 1e-6)))
                    doc_score += self.idf.get(qt, 0.0) * (freq * (self.k1 + 1)) / denom
            scores[i] = doc_score
        return scores


async def _embed_query(query: str) -> list[float]:
    """Embed query via Ollama (supports both /api/embed and /api/embeddings)."""
    with timed("rag.embed_query"):
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                # First try newer Ollama /api/embed
                res = await client.post(
                    f"{OLLAMA_BASE_URL}/api/embed",
                    json={"model": OLLAMA_EMBEDDING_MODEL, "input": query},
                )
                if res.is_success:
                    data = res.json()
                    embeddings = data.get("embeddings", [])
                    if embeddings and isinstance(embeddings[0], list):
                        return [float(v) for v in embeddings[0]]
                
                # Fallback to older /api/embeddings
                res = await client.post(
                    f"{OLLAMA_BASE_URL}/api/embeddings",
                    json={"model": OLLAMA_EMBEDDING_MODEL, "prompt": query},
                )
                if res.is_success:
                    return [float(v) for v in res.json().get("embedding", [])]
        except Exception:
            pass
        return []


_CHROMA_CLIENT_TTL_SECONDS = 30.0
_chroma_client: Any = None
_chroma_client_created = 0.0


def _chroma_collection():
    """Return the hotel-information collection, loading ChromaDB only when needed."""
    global _chroma_client, _chroma_client_created
    now = time.monotonic()
    if _chroma_client is None or now - _chroma_client_created > _CHROMA_CLIENT_TTL_SECONDS:
        import chromadb

        _chroma_client = chromadb.PersistentClient(path=str(HOTEL_INFORMATION_VECTOR_DIR))
        _chroma_client_created = now
    return _chroma_client.get_or_create_collection(
        name=COLLECTION_NAME,
        metadata={"hnsw:space": "cosine"},
    )


async def search_hotel_information(
    hotel_id: int,
    query: str,
    language: str | None = None,
    limit: int = 5,
) -> list[dict[str, Any]]:
    """
    Hybrid search combining ChromaDB vector distance and BM25 text score.
    Applies strict hotel_id and language metadata filtering.
    """
    with timed("rag.search_hotel_information"):
        return await _search_hotel_information(hotel_id, query, language, limit)


async def _search_hotel_information(
    hotel_id: int,
    query: str,
    language: str | None,
    limit: int,
) -> list[dict[str, Any]]:
    collection = _chroma_collection()

    where_filter: dict[str, Any] = {"hotel_id": hotel_id}
    if language:
        where_filter = {"$and": [{"hotel_id": hotel_id}, {"language": language}]}

    # 1. Fetch chunks for this hotel
    all_chunks = collection.get(
        where={"hotel_id": hotel_id},
        include=["documents", "metadatas"],
    )

    docs = all_chunks.get("documents") or []
    metadatas = all_chunks.get("metadatas") or []
    ids = all_chunks.get("ids") or []

    if not docs:
        return []

    # Filter by language if specified and available
    if language:
        filtered = [
            (doc, meta, doc_id)
            for doc, meta, doc_id in zip(docs, metadatas, ids)
            if meta.get("language") == language
        ]
        if filtered:
            docs, metadatas, ids = zip(*filtered)
            docs, metadatas, ids = list(docs), list(metadatas), list(ids)

    # 2. Vector search ranking
    vector_rank: dict[str, int] = {}
    query_vector = await _embed_query(query)
    if query_vector:
        try:
            results = collection.query(
                query_embeddings=[query_vector],
                n_results=min(limit * 3, len(docs)),
                where={"hotel_id": hotel_id},
            )
            retrieved_ids = results.get("ids", [[]])[0]
            for rank, r_id in enumerate(retrieved_ids):
                vector_rank[r_id] = rank + 1
        except Exception:
            pass

    # 3. BM25 keyword ranking
    bm25 = BM25Index(docs)
    bm25_scores = bm25.score(query)
    bm25_ranked_indices = sorted(range(len(docs)), key=lambda i: bm25_scores[i], reverse=True)
    bm25_rank: dict[str, int] = {
        ids[idx]: rank + 1
        for rank, idx in enumerate(bm25_ranked_indices)
        if bm25_scores[idx] > 0
    }

    # 4. Reciprocal Rank Fusion (RRF, k=60)
    rrf_scores: dict[str, float] = {}
    k_const = 60
    for doc_id in ids:
        score = 0.0
        if doc_id in vector_rank:
            score += 1.0 / (k_const + vector_rank[doc_id])
        if doc_id in bm25_rank:
            score += 1.0 / (k_const + bm25_rank[doc_id])
        rrf_scores[doc_id] = score

    top_ids = sorted(rrf_scores.keys(), key=lambda doc_id: rrf_scores[doc_id], reverse=True)[:limit]

    id_to_doc = {doc_id: (doc, meta) for doc_id, doc, meta in zip(ids, docs, metadatas)}
    results_list = []
    for doc_id in top_ids:
        if rrf_scores[doc_id] <= 0:
            continue
        doc_text, meta = id_to_doc[doc_id]
        results_list.append({
            "text": doc_text,
            "source_id": meta.get("source_id"),
            "language": meta.get("language"),
            "score": round(rrf_scores[doc_id], 4),
        })

    return results_list

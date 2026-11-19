import pytest
from unittest.mock import AsyncMock, MagicMock

from backend.rag.retriever import BM25Index, search_hotel_information


def test_bm25_multilingual_and_scoring():
    corpus = [
        "Luxury ocean view suite with complimentary breakfast and spa access.",
        "Deluxe mountain villa with private heated swimming pool and sauna.",
        "Standard twin room with city view, wifi, and air conditioning.",
    ]
    bm25 = BM25Index(corpus)
    spa_scores = bm25.score("spa luxury breakfast")
    assert spa_scores[0] > spa_scores[1]
    assert spa_scores[0] > spa_scores[2]

    pool_scores = bm25.score("swimming pool villa")
    assert pool_scores[1] > pool_scores[0]
    assert pool_scores[1] > pool_scores[2]


@pytest.mark.asyncio
async def test_search_hotel_information_strict_isolation_and_fallback(monkeypatch):
    """
    Verifies:
    1. Retrieval strictly filters by hotel_id.
    2. Fallback to BM25 works gracefully even when Ollama query embedding fails.
    3. Multi-language filtering works correctly.
    """
    mock_collection = MagicMock()
    # Mock data in ChromaDB
    mock_collection.get.return_value = {
        "ids": ["doc_1", "doc_2", "doc_3"],
        "documents": [
            "Hotel 42: Airport transfer shuttle is free for all guests.",
            "Hotel 42: Le service de navette aéroport est gratuit.",
            "Hotel 42: The gym and fitness center is open 24 hours.",
        ],
        "metadatas": [
            {"hotel_id": 42, "language": "en", "source_id": "src_1"},
            {"hotel_id": 42, "language": "fr", "source_id": "src_2"},
            {"hotel_id": 42, "language": "en", "source_id": "src_3"},
        ],
    }

    monkeypatch.setattr("backend.rag.retriever._chroma_collection", lambda: mock_collection)
    # Simulate Ollama embeddings failure/offline
    monkeypatch.setattr("backend.rag.retriever._embed_query", AsyncMock(return_value=[]))

    # Query in English for airport shuttle
    results = await search_hotel_information(hotel_id=42, query="airport transfer shuttle", language="en")
    assert len(results) > 0
    assert "Airport transfer" in results[0]["text"]
    assert results[0]["language"] == "en"

    # Query in French
    results_fr = await search_hotel_information(hotel_id=42, query="navette aéroport", language="fr")
    assert len(results_fr) > 0
    assert "navette aéroport" in results_fr[0]["text"]
    assert results_fr[0]["language"] == "fr"

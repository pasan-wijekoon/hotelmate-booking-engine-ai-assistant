from unittest.mock import AsyncMock, MagicMock
import pytest

from backend.rag.retriever import BM25Index, search_hotel_information
from backend.tools.default_agent_tools.common import SessionContext
from backend.tools.default_agent_tools.hotel_information_tools import build_tools


def test_bm25_ranking():
    docs = [
        "The hotel swimming pool is open from 7 AM to 10 PM daily.",
        "Airport shuttle service is available on request with extra fee.",
        "Check-in time starts at 2 PM and check-out is by 11 AM.",
    ]
    bm25 = BM25Index(docs)
    scores = bm25.score("pool swimming hours")
    assert scores[0] > scores[1]
    assert scores[0] > scores[2]


@pytest.mark.asyncio
async def test_hotel_information_tools_integration(monkeypatch):
    ctx = SessionContext(hotel_id=42, session_id="test-session", language="en")
    tools = build_tools(ctx)
    assert len(tools) == 1
    assert tools[0].name == "search_hotel_information"

    # Mock search_hotel_information to return verified hotel doc snippets
    mock_search = AsyncMock(return_value=[
        {
            "text": "Check-in is at 2:00 PM. Check-out is at 11:00 AM.",
            "source_id": "src_1",
            "language": "en",
            "score": 0.032,
            "title": "Hotel Check-in Policy",
        }
    ])
    monkeypatch.setattr(
        "backend.tools.default_agent_tools.hotel_information_tools.search_hotel_information",
        mock_search,
    )

    res = await tools[0].fn(query="What is check in time?")
    assert res["success"] is True
    assert res["data"]["found"] is True
    assert len(res["data"]["snippets"]) == 1
    assert "2:00 PM" in res["data"]["snippets"][0]["text"]
    assert res["data"]["snippets"][0]["source_id"] == "src_1"
    assert res["data"]["snippets"][0]["title"] == "Hotel Check-in Policy"


@pytest.mark.asyncio
async def test_hotel_information_tools_empty_query():
    ctx = SessionContext(hotel_id=42, session_id="test-session")
    tools = build_tools(ctx)
    res = await tools[0].fn(query="   ")
    assert res["success"] is False
    assert res["error"]["code"] == "invalid_query"


@pytest.mark.asyncio
async def test_hotel_information_tools_not_found(monkeypatch):
    ctx = SessionContext(hotel_id=42, session_id="test-session")
    tools = build_tools(ctx)

    mock_search = AsyncMock(return_value=[])
    monkeypatch.setattr(
        "backend.tools.default_agent_tools.hotel_information_tools.search_hotel_information",
        mock_search,
    )

    res = await tools[0].fn(query="Is there helicopter parking?")
    assert res["success"] is True
    assert res["data"]["found"] is False
    assert "contact the front desk" in res["data"]["message"].lower()
    assert res["data"]["snippets"] == []


@pytest.mark.asyncio
async def test_hotel_information_tools_error_handling(monkeypatch):
    ctx = SessionContext(hotel_id=42, session_id="test-session")
    tools = build_tools(ctx)

    mock_search = AsyncMock(side_effect=RuntimeError("Index offline"))
    monkeypatch.setattr(
        "backend.tools.default_agent_tools.hotel_information_tools.search_hotel_information",
        mock_search,
    )

    res = await tools[0].fn(query="Do you allow pets?")
    assert res["success"] is False
    assert res["error"]["code"] == "retrieval_failed"
    assert res["error"]["retryable"] is True

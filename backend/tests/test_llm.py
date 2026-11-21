import httpx
import pytest

from backend.coordinator.llm import OpenRouterChatClient, LLMError


@pytest.mark.asyncio
async def test_openrouter_chat_client_sends_openai_compatible_request(monkeypatch):
    captured = {}

    async def fake_post(self, url, **kwargs):
        captured.update(url=url, **kwargs)
        return httpx.Response(200, json={"choices": [{"message": {
            "role": "assistant", "content": "Choose a room", "tool_calls": [
                {"id": "call-1", "type": "function", "function": {"name": "check", "arguments": "{}"}}
            ]
        }}]})

    monkeypatch.setattr(httpx.AsyncClient, "post", fake_post)
    client = OpenRouterChatClient(model="google/gemma-4-26b-a4b-it:free", api_key="secret")
    result = await client.chat([{"role": "user", "content": "Find a room"}], tools=[{"type": "function"}])

    assert captured["url"] == "https://openrouter.ai/api/v1/chat/completions"
    assert captured["headers"]["Authorization"] == "Bearer secret"
    assert captured["json"]["model"] == "google/gemma-4-26b-a4b-it:free"
    assert captured["json"]["tools"] == [{"type": "function"}]
    assert result["content"] == "Choose a room"
    assert result["tool_calls"][0]["id"] == "call-1"


@pytest.mark.asyncio
async def test_openrouter_rejects_malformed_response(monkeypatch):
    async def fake_post(self, url, **kwargs):
        return httpx.Response(200, json={"choices": []})

    monkeypatch.setattr(httpx.AsyncClient, "post", fake_post)
    with pytest.raises(LLMError, match="malformed"):
        await OpenRouterChatClient(api_key="secret").chat([])

import pytest
import httpx

from backend.coordinator.llm import NVIDIAChatClient, LLMError


@pytest.mark.asyncio
async def test_nvidia_chat_client_sends_openai_compatible_request(monkeypatch):
    captured = {}

    async def fake_post(self, url, **kwargs):
        captured.update(url=url, **kwargs)
        return httpx.Response(200, json={"choices": [{"message": {
            "role": "assistant",
            "content": "Choose a room",
            "tool_calls": [{
                "id": "call-1",
                "type": "function",
                "function": {"name": "check", "arguments": "{}"},
            }],
        }}]})

    monkeypatch.setattr(httpx.AsyncClient, "post", fake_post)
    client = NVIDIAChatClient(
        model="mistralai/mistral-large-4-1t-a52b",
        api_key="secret",
    )
    result = await client.chat(
        [{"role": "user", "content": "Find a room"}],
        tools=[{"type": "function"}],
    )

    assert captured["url"] == "https://integrate.api.nvidia.com/v1/chat/completions"
    assert captured["headers"]["Authorization"] == "Bearer secret"
    assert captured["json"]["model"] == "mistralai/mistral-large-4-1t-a52b"
    assert captured["json"]["tools"] == [{"type": "function"}]
    assert result["content"] == "Choose a room"
    assert result["tool_calls"][0]["id"] == "call-1"


@pytest.mark.asyncio
async def test_nvidia_rejects_malformed_response(monkeypatch):
    async def fake_post(self, url, **kwargs):
        return httpx.Response(200, json={"choices": []})

    monkeypatch.setattr(httpx.AsyncClient, "post", fake_post)
    with pytest.raises(LLMError, match="malformed"):
        await NVIDIAChatClient(api_key="secret").chat([])

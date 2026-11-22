import httpx
import pytest
import backend.coordinator.llm as llm_module

from backend.coordinator.llm import (
    FakeChatClient,
    LLMError,
    LLMUnavailable,
    NVIDIAChatClient,
)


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


@pytest.mark.asyncio
async def test_nvidia_authentication_failure_is_not_retried(monkeypatch):
    attempts = 0

    async def fake_post(self, url, **kwargs):
        nonlocal attempts
        attempts += 1
        return httpx.Response(401, json={"detail": "invalid key"})

    monkeypatch.setattr(httpx.AsyncClient, "post", fake_post)
    client = NVIDIAChatClient(api_key="bad-key", max_retries=3)

    with pytest.raises(LLMError) as exc_info:
        await client.chat([])

    assert exc_info.value.error_code == "llm_auth"
    assert attempts == 1


@pytest.mark.asyncio
async def test_nvidia_read_timeout_is_single_attempt(monkeypatch):
    attempts = 0

    async def fake_post(self, url, **kwargs):
        nonlocal attempts
        attempts += 1
        raise httpx.ReadTimeout("slow response")

    monkeypatch.setattr(httpx.AsyncClient, "post", fake_post)
    client = NVIDIAChatClient(api_key="secret", max_retries=3)

    with pytest.raises(LLMUnavailable, match="timed out"):
        await client.chat([], timeout=2.0)

    assert attempts == 1


@pytest.mark.asyncio
async def test_nvidia_connect_failure_retries(monkeypatch):
    attempts = 0

    async def fake_post(self, url, **kwargs):
        nonlocal attempts
        attempts += 1
        raise httpx.ConnectError("offline")

    monkeypatch.setattr(httpx.AsyncClient, "post", fake_post)
    client = NVIDIAChatClient(api_key="secret", max_retries=1, retry_delay=0)

    with pytest.raises(LLMUnavailable):
        await client.chat([])

    assert attempts == 2


@pytest.mark.asyncio
async def test_fake_chat_propagates_timeout_in_call_record():
    client = FakeChatClient([{
        "role": "assistant",
        "content": "Hello",
    }])

    await client.chat([{"role": "user", "content": "Hello"}], timeout=12.5)

    assert client.calls[0]["timeout"] == 12.5


@pytest.mark.asyncio
async def test_validate_llm_connectivity_reports_missing_api_key(monkeypatch):
    monkeypatch.setattr(llm_module, "NVIDIA_API_KEY", "")

    result = await llm_module.validate_llm_connectivity()

    assert result["healthy"] is False
    assert "NVIDIA_API_KEY" in result["error"]

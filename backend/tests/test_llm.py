import httpx
import pytest
import backend.llm as llm_module
from unittest.mock import MagicMock

from backend.observability import langfuse as langfuse_module

from backend.llm import (
    FakeChatClient,
    LLMError,
    LLMUnavailable,
    NVIDIAChatClient,
)


def _mock_langfuse_client(monkeypatch):
    mock_client = MagicMock()
    observations = []
    contexts = []
    for _ in range(3):
        observation = MagicMock()
        context = MagicMock()
        context.__enter__.return_value = observation
        observations.append(observation)
        contexts.append(context)
    mock_client.start_as_current_observation.side_effect = contexts
    monkeypatch.setattr(langfuse_module, "_client", mock_client)
    monkeypatch.setattr(langfuse_module, "_client_initialized", True)
    return mock_client, observations


def test_langfuse_client_uses_configured_keys_and_host(monkeypatch):
    sdk_client = MagicMock()
    sdk_constructor = MagicMock(return_value=sdk_client)
    monkeypatch.setattr(langfuse_module, "Langfuse", sdk_constructor)
    monkeypatch.setattr(langfuse_module, "_client", None)
    monkeypatch.setattr(langfuse_module, "_client_initialized", False)
    monkeypatch.setattr(langfuse_module, "LANGFUSE_ENABLED", True)
    monkeypatch.setattr(langfuse_module, "LANGFUSE_PUBLIC_KEY", "pk-test")
    monkeypatch.setattr(langfuse_module, "LANGFUSE_SECRET_KEY", "sk-test")
    monkeypatch.setattr(langfuse_module, "LANGFUSE_BASE_URL", "https://langfuse.example.test")

    assert langfuse_module.get_langfuse_client() is sdk_client
    sdk_constructor.assert_called_once_with(
        public_key="pk-test",
        secret_key="sk-test",
        base_url="https://langfuse.example.test",
        tracing_enabled=True,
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
async def test_nvidia_chat_records_sanitized_generation_with_usage(monkeypatch):
    mock_client, observations = _mock_langfuse_client(monkeypatch)

    async def fake_post(self, url, **kwargs):
        return httpx.Response(200, json={
            "choices": [{
                "message": {"role": "assistant", "content": "Hello"},
                "finish_reason": "stop",
            }],
            "usage": {"prompt_tokens": 4, "completion_tokens": 2, "total_tokens": 6},
        })

    monkeypatch.setattr(httpx.AsyncClient, "post", fake_post)
    with langfuse_module.start_trace("test.run", session_id="session-1"):
        await NVIDIAChatClient(api_key="secret").chat([
            {
                "role": "user",
                "content": (
                    'Email me at guest@example.com; {"guest_email": "guest@example.com", '
                    '"api_key": "api-secret", '
                    '"payment_url": "https://checkout.example/pay?token=secret"} '
                    "Bearer token-secret; 1234 5678 9012 3456"
                ),
            },
        ])

    generation_update = observations[2].update.call_args.kwargs
    assert generation_update["usage_details"] == {
        "input": 4,
        "output": 2,
        "total": 6,
    }
    generation_input = mock_client.start_as_current_observation.call_args_list[2].kwargs["input"]
    sanitized_input = generation_input[0]["content"]
    assert "guest@example.com" not in sanitized_input
    assert "api-secret" not in sanitized_input
    assert "token-secret" not in sanitized_input
    assert "checkout.example" not in sanitized_input
    assert "1234 5678 9012 3456" not in sanitized_input


@pytest.mark.asyncio
async def test_nvidia_chat_stream_records_sanitized_generation(monkeypatch):
    _, observations = _mock_langfuse_client(monkeypatch)

    async def fake_stream(self, messages, **kwargs):
        yield "Hello "
        yield "guest@example.com"

    monkeypatch.setattr(NVIDIAChatClient, "_chat_stream", fake_stream)
    client = NVIDIAChatClient(api_key="secret")
    with langfuse_module.start_trace("test.stream", session_id="session-1"):
        output = [chunk async for chunk in client.chat_stream([
            {"role": "user", "content": "Say hello"},
        ])]

    assert output == ["Hello ", "guest@example.com"]
    generation_update = observations[2].update.call_args.kwargs
    assert generation_update["output"] == "Hello [REDACTED_EMAIL]"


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

import httpx
import pytest

from backend.service import openrouter_chat_service


@pytest.mark.asyncio
async def test_generate_openrouter_reply_sends_openai_compatible_chat_request(monkeypatch):
    monkeypatch.setattr(openrouter_chat_service, "OPENROUTER_API_KEY", "test-key")
    monkeypatch.setattr(
        openrouter_chat_service, "OPENROUTER_MODEL", "google/gemma-4-26b-a4b-it"
    )
    request_data = {}

    class MockAsyncClient:
        def __init__(self, timeout):
            assert timeout == 30.0

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, traceback):
            return False

        async def post(self, url, *, headers, json):
            request_data.update(url=url, headers=headers, json=json)
            return httpx.Response(
                200,
                json={"choices": [{"message": {"content": "  Welcome!  "}}]},
                request=httpx.Request("POST", url),
            )

    monkeypatch.setattr(openrouter_chat_service.httpx, "AsyncClient", MockAsyncClient)
    reply = await openrouter_chat_service.generate_openrouter_reply(
        [
            {"role": "user", "content": "Hi"},
            {"role": "model", "content": "Hello"},
        ]
    )

    assert reply == "Welcome!"
    assert request_data["url"] == openrouter_chat_service.OPENROUTER_API_URL
    assert request_data["headers"] == {"Authorization": "Bearer test-key"}
    assert request_data["json"]["model"] == "google/gemma-4-26b-a4b-it"
    assert request_data["json"]["messages"][0]["role"] == "system"
    assert request_data["json"]["messages"][1:] == [
        {"role": "user", "content": "Hi"},
        {"role": "assistant", "content": "Hello"},
    ]


@pytest.mark.asyncio
async def test_generate_openrouter_reply_requires_api_key(monkeypatch):
    monkeypatch.setattr(openrouter_chat_service, "OPENROUTER_API_KEY", "")

    with pytest.raises(
        openrouter_chat_service.OpenRouterConfigurationError,
        match="OpenRouter is not configured",
    ):
        await openrouter_chat_service.generate_openrouter_reply(
            [{"role": "user", "content": "Hi"}]
        )


@pytest.mark.asyncio
async def test_generate_openrouter_reply_reports_provider_http_errors(monkeypatch):
    monkeypatch.setattr(openrouter_chat_service, "OPENROUTER_API_KEY", "test-key")

    class MockAsyncClient:
        def __init__(self, timeout):
            assert timeout == 30.0

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, traceback):
            return False

        async def post(self, url, *, headers, json):
            return httpx.Response(502, request=httpx.Request("POST", url))

    monkeypatch.setattr(openrouter_chat_service.httpx, "AsyncClient", MockAsyncClient)

    with pytest.raises(
        openrouter_chat_service.OpenRouterProviderError,
        match="OpenRouter could not generate a response",
    ):
        await openrouter_chat_service.generate_openrouter_reply(
            [{"role": "user", "content": "Hi"}]
        )


@pytest.mark.asyncio
async def test_generate_openrouter_reply_rejects_empty_response(monkeypatch):
    monkeypatch.setattr(openrouter_chat_service, "OPENROUTER_API_KEY", "test-key")

    class MockAsyncClient:
        def __init__(self, timeout):
            assert timeout == 30.0

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, traceback):
            return False

        async def post(self, url, *, headers, json):
            return httpx.Response(
                200,
                json={"choices": [{"message": {"content": "  "}}]},
                request=httpx.Request("POST", url),
            )

    monkeypatch.setattr(openrouter_chat_service.httpx, "AsyncClient", MockAsyncClient)

    with pytest.raises(
        openrouter_chat_service.OpenRouterProviderError,
        match="OpenRouter returned an empty response",
    ):
        await openrouter_chat_service.generate_openrouter_reply(
            [{"role": "user", "content": "Hi"}]
        )

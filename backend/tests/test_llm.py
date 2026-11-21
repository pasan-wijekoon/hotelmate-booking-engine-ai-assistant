from unittest.mock import AsyncMock, MagicMock, patch
import pytest

from backend.coordinator.llm import GroqChatClient, LLMError


@pytest.mark.asyncio
async def test_groq_chat_client_sends_openai_compatible_request():
    fake_tool_call = MagicMock()
    fake_tool_call.id = "call-1"
    fake_tool_call.type = "function"
    fake_tool_call.function.name = "check"
    fake_tool_call.function.arguments = "{}"

    fake_message = MagicMock()
    fake_message.content = "Choose a room"
    fake_message.tool_calls = [fake_tool_call]

    fake_choice = MagicMock()
    fake_choice.message = fake_message

    fake_response = MagicMock()
    fake_response.choices = [fake_choice]

    mock_create = AsyncMock(return_value=fake_response)

    client = GroqChatClient(model="openai/gpt-oss-120b", api_key="secret")
    with patch.object(client.client.chat.completions, "create", mock_create):
        result = await client.chat(
            [{"role": "user", "content": "Find a room"}],
            tools=[{"type": "function"}],
        )

    mock_create.assert_called_once()
    call_kwargs = mock_create.call_args.kwargs
    assert call_kwargs["model"] == "openai/gpt-oss-120b"
    assert call_kwargs["tools"] == [{"type": "function"}]
    assert result["content"] == "Choose a room"
    assert result["tool_calls"][0]["id"] == "call-1"


@pytest.mark.asyncio
async def test_groq_rejects_malformed_response():
    fake_response = MagicMock()
    fake_response.choices = []

    mock_create = AsyncMock(return_value=fake_response)

    client = GroqChatClient(api_key="secret")
    with patch.object(client.client.chat.completions, "create", mock_create):
        with pytest.raises(LLMError, match="malformed"):
            await client.chat([])

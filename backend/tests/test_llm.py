from unittest.mock import patch

from backend.coordinator.llm import GeminiChatClient


def test_gemini_chat_client_uses_supported_model_keyword():
    with patch("agent_framework_gemini.GeminiChatClient") as framework_client:
        GeminiChatClient(model="test-gemini-model", api_key="test-api-key")

    framework_client.assert_called_once_with(
        model="test-gemini-model",
        api_key="test-api-key",
    )

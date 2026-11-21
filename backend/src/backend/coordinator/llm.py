"""
Ollama / LLM client wrapper supporting chat completion, function/tool calling,
and test doubling via FakeChatClient.
"""

from typing import Any
import httpx

from backend.config import (
    LLM_CLOUD,
    OPENROUTER_API_KEY,
    OPENROUTER_BASE_URL,
    OPENROUTER_MODEL,
    OLLAMA_BASE_URL,
    OLLAMA_CHAT_MODEL,
)


class LLMError(RuntimeError):
    pass


class LLMUnavailable(LLMError):
    pass


class OllamaChatClient:
    """Async chat client connecting to a local Ollama server."""

    def __init__(
        self,
        model: str | None = None,
        base_url: str | None = None,
        timeout: float = 30.0,
    ):
        self.model = (model or OLLAMA_CHAT_MODEL).strip()
        self.base_url = (base_url or OLLAMA_BASE_URL).rstrip("/")
        self.timeout = timeout

    async def chat(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        temperature: float = 0.2,
    ) -> dict[str, Any]:
        """
        Sends chat completion request.
        Returns OpenAI-style message dict: {"role": "assistant", "content": ..., "tool_calls": [...]}
        """
        body: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "stream": False,
        }
        if tools:
            body["tools"] = tools

        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                res = await client.post(
                    f"{self.base_url}/api/chat",
                    json=body,
                )
        except httpx.TimeoutException as exc:
            raise LLMUnavailable("Ollama request timed out.") from exc
        except httpx.RequestError as exc:
            raise LLMUnavailable(f"Network error communicating with Ollama: {exc}") from exc

        if not res.is_success:
            raise LLMError(f"Ollama returned HTTP {res.status_code}: {res.text[:200]}")

        try:
            payload = res.json()
            message = payload["message"]
            return {"role": "assistant", "content": message.get("content", ""), "tool_calls": message.get("tool_calls", [])}
        except (KeyError, IndexError, ValueError) as exc:
            raise LLMError("Ollama returned malformed JSON response.") from exc


class OpenRouterChatClient:
    """Async chat client for OpenRouter's OpenAI-compatible API."""

    def __init__(self, model: str = OPENROUTER_MODEL, api_key: str = OPENROUTER_API_KEY,
                 base_url: str = OPENROUTER_BASE_URL, timeout: float = 60.0):
        self.model = model
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    async def chat(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        temperature: float = 0.2,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {"model": self.model, "messages": messages, "temperature": temperature}
        if tools:
            body["tools"] = tools
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                res = await client.post(
                    f"{self.base_url}/chat/completions", json=body,
                    headers={"Authorization": f"Bearer {self.api_key}"},
                )
        except httpx.TimeoutException as exc:
            raise LLMUnavailable("OpenRouter request timed out.") from exc
        except httpx.RequestError as exc:
            raise LLMUnavailable(f"Network error communicating with OpenRouter: {exc}") from exc
        if not res.is_success:
            raise LLMError(f"OpenRouter returned HTTP {res.status_code}: {res.text[:200]}")
        try:
            message = res.json()["choices"][0]["message"]
            return {"role": "assistant", "content": message.get("content") or "",
                    "tool_calls": message.get("tool_calls", []) or []}
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise LLMError("OpenRouter returned malformed JSON response.") from exc


def create_chat_client():
    return OpenRouterChatClient() if LLM_CLOUD else OllamaChatClient()


class FakeChatClient:
    """Test double for scripting assistant responses and tool calls deterministically."""

    def __init__(self, script: list[dict[str, Any]] | None = None):
        self.script = list(script or [])
        self.calls: list[dict[str, Any]] = []

    def queue_response(self, response: dict[str, Any]) -> None:
        self.script.append(response)

    async def chat(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        temperature: float = 0.2,
    ) -> dict[str, Any]:
        self.calls.append({"messages": messages, "tools": tools})
        if not self.script:
            return {"role": "assistant", "content": "I am here to help you with your booking."}
        return self.script.pop(0)

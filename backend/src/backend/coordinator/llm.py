"""
OpenRouter / LLM client wrapper supporting chat completion, function/tool calling,
and test doubling via FakeChatClient.
"""

from typing import Any, Callable, Mapping
import json
import httpx

from backend.config import (
    OPENROUTER_API_KEY,
    OPENROUTER_BASE_URL,
    OPENROUTER_MODEL,
)


class LLMError(RuntimeError):
    pass


class LLMUnavailable(LLMError):
    pass


class OpenRouterChatClient:
    """Async chat client connecting to OpenRouter (OpenAI-compatible)."""

    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        base_url: str | None = None,
        timeout: float = 30.0,
    ):
        self.api_key = (api_key or OPENROUTER_API_KEY or "").strip()
        self.model = (model or OPENROUTER_MODEL or "google/gemma-4-26b-a4b-it").strip()
        self.base_url = (base_url or OPENROUTER_BASE_URL or "https://openrouter.ai/api/v1").rstrip("/")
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
        if not self.api_key:
            raise LLMUnavailable("LLM is not configured.")

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": "https://hotelmate.app",
            "X-Title": "HotelMate Booking Engine AI",
        }
        body: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
        }
        if tools:
            body["tools"] = tools

        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                res = await client.post(
                    f"{self.base_url}/chat/completions",
                    headers=headers,
                    json=body,
                )
        except httpx.TimeoutException as exc:
            raise LLMUnavailable("OpenRouter request timed out.") from exc
        except httpx.RequestError as exc:
            raise LLMUnavailable(f"Network error communicating with OpenRouter: {exc}") from exc

        if not res.is_success:
            raise LLMError(f"OpenRouter returned HTTP {res.status_code}: {res.text[:200]}")

        try:
            payload = res.json()
            choice = payload["choices"][0]["message"]
            return choice
        except (KeyError, IndexError, ValueError) as exc:
            raise LLMError("OpenRouter returned malformed JSON response.") from exc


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

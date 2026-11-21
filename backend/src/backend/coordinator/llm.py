"""
LLM client wrapper supporting chat completion, function/tool calling,
and test doubling via FakeChatClient.

Cloud provider: Groq (via official groq Python SDK)
Local provider:  Ollama (via HTTP)
"""

from typing import Any
import asyncio
import logging
import httpx

from groq import AsyncGroq
from groq import AuthenticationError, RateLimitError, APIStatusError, APIConnectionError, APITimeoutError

from backend.config import (
    LLM_CLOUD,
    GROQ_API_KEY,
    GROQ_BASE_URL,
    GROQ_MODEL,
    OLLAMA_BASE_URL,
    OLLAMA_CHAT_MODEL,
    LLM_MAX_RETRIES,
    LLM_RETRY_DELAY,
)

logger = logging.getLogger(__name__)


class LLMError(RuntimeError):
    """Base exception for LLM-related errors."""
    def __init__(self, message: str, error_code: str = "llm_error", status_code: int | None = None):
        super().__init__(message)
        self.error_code = error_code
        self.status_code = status_code


class LLMUnavailable(LLMError):
    """Exception for transient network/connectivity issues."""
    def __init__(self, message: str = "LLM service is temporarily unavailable."):
        super().__init__(message, error_code="llm_unavailable")


class OllamaChatClient:
    """Async chat client connecting to a local Ollama server."""

    def __init__(
        self,
        model: str | None = None,
        base_url: str | None = None,
        timeout: float = 30.0,
        max_retries: int | None = None,
        retry_delay: float | None = None,
    ):
        self.model = (model or OLLAMA_CHAT_MODEL).strip()
        self.base_url = (base_url or OLLAMA_BASE_URL).rstrip("/")
        self.timeout = timeout
        self.max_retries = max_retries if max_retries is not None else LLM_MAX_RETRIES
        self.retry_delay = retry_delay if retry_delay is not None else LLM_RETRY_DELAY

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

        last_exception = None
        res = None
        for attempt in range(self.max_retries + 1):
            try:
                async with httpx.AsyncClient(timeout=self.timeout) as client:
                    res = await client.post(
                        f"{self.base_url}/api/chat",
                        json=body,
                    )
            except httpx.TimeoutException as exc:
                last_exception = exc
                logger.warning(f"Ollama timeout on attempt {attempt + 1}/{self.max_retries + 1}")
                if attempt < self.max_retries:
                    await asyncio.sleep(self.retry_delay * (2 ** attempt))
                    continue
                raise LLMUnavailable("Ollama request timed out after retries.") from exc
            except httpx.RequestError as exc:
                last_exception = exc
                logger.warning(f"Ollama network error on attempt {attempt + 1}/{self.max_retries + 1}: {exc}")
                if attempt < self.max_retries:
                    await asyncio.sleep(self.retry_delay * (2 ** attempt))
                    continue
                raise LLMUnavailable(f"Network error communicating with Ollama: {exc}") from exc

            # Success — process response
            break

        if res is None or not res.is_success:
            if res is None:
                raise LLMUnavailable("Ollama did not respond.")
            error_text = res.text[:500]
            logger.error(f"Ollama HTTP {res.status_code} error: {error_text}")
            if res.status_code in (401, 403):
                raise LLMError(
                    f"Ollama authentication failed (HTTP {res.status_code})",
                    error_code="llm_auth",
                    status_code=res.status_code,
                )
            elif res.status_code == 429:
                raise LLMError(
                    "Ollama rate limit exceeded. Please wait and try again.",
                    error_code="llm_rate_limit",
                    status_code=res.status_code,
                )
            elif res.status_code >= 500:
                raise LLMError(
                    f"Ollama server error (HTTP {res.status_code})",
                    error_code="llm_server_error",
                    status_code=res.status_code,
                )
            else:
                raise LLMError(
                    f"Ollama returned HTTP {res.status_code}: {error_text}",
                    error_code="llm_error",
                    status_code=res.status_code,
                )

        try:
            payload = res.json()
            message = payload["message"]
            return {
                "role": "assistant",
                "content": message.get("content", ""),
                "tool_calls": message.get("tool_calls", []),
            }
        except (KeyError, IndexError, ValueError) as exc:
            logger.error(f"Ollama malformed response: {res.text[:500]}")
            raise LLMError("Ollama returned malformed JSON response.", error_code="llm_malformed") from exc


class GroqChatClient:
    """Async chat client for Groq using the official Groq Python SDK."""

    def __init__(
        self,
        model: str = GROQ_MODEL,
        api_key: str = GROQ_API_KEY,
        base_url: str = GROQ_BASE_URL,
        timeout: float = 60.0,
        max_retries: int | None = None,
        retry_delay: float | None = None,
    ):
        self.model = model
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.max_retries = max_retries if max_retries is not None else LLM_MAX_RETRIES
        self.retry_delay = retry_delay if retry_delay is not None else LLM_RETRY_DELAY
        self.client = AsyncGroq(api_key=self.api_key, base_url=self.base_url, timeout=self.timeout)

    async def chat(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        temperature: float = 0.2,
    ) -> dict[str, Any]:
        """
        Sends a chat completion request via the Groq SDK.
        Returns OpenAI-style message dict: {"role": "assistant", "content": ..., "tool_calls": [...]}
        """
        last_exception = None

        for attempt in range(self.max_retries + 1):
            try:
                kwargs: dict[str, Any] = {
                    "model": self.model,
                    "messages": messages,
                    "temperature": temperature,
                }
                if tools:
                    kwargs["tools"] = tools

                response = await self.client.chat.completions.create(**kwargs)

                if not response.choices:
                    raise LLMError("Groq returned malformed response.", error_code="llm_malformed")

                message = response.choices[0].message
                result: dict[str, Any] = {
                    "role": "assistant",
                    "content": message.content or "",
                    "tool_calls": [],
                }
                if message.tool_calls:
                    result["tool_calls"] = [
                        {
                            "id": tc.id,
                            "type": tc.type,
                            "function": {
                                "name": tc.function.name,
                                "arguments": tc.function.arguments,
                            },
                        }
                        for tc in message.tool_calls
                    ]
                return result

            except APITimeoutError as exc:
                last_exception = exc
                logger.warning(f"Groq timeout on attempt {attempt + 1}/{self.max_retries + 1}")
                if attempt < self.max_retries:
                    await asyncio.sleep(self.retry_delay * (2 ** attempt))
                    continue
                raise LLMUnavailable("Groq request timed out after retries.") from exc

            except APIConnectionError as exc:
                last_exception = exc
                logger.warning(
                    f"Groq connection error on attempt {attempt + 1}/{self.max_retries + 1}: {exc}"
                )
                if attempt < self.max_retries:
                    await asyncio.sleep(self.retry_delay * (2 ** attempt))
                    continue
                raise LLMUnavailable(f"Network error communicating with Groq: {exc}") from exc

            except AuthenticationError as exc:
                logger.error(f"Groq authentication error: {exc}")
                raise LLMError(
                    "Groq authentication failed. Please check your GROQ_API_KEY in the .env file.",
                    error_code="llm_auth",
                    status_code=401,
                ) from exc

            except RateLimitError as exc:
                logger.error(f"Groq rate limit error: {exc}")
                raise LLMError(
                    "Groq rate limit exceeded. Please wait a moment and try again.",
                    error_code="llm_rate_limit",
                    status_code=429,
                ) from exc

            except APIStatusError as exc:
                status = exc.status_code
                logger.error(f"Groq API status error ({status}): {exc}")
                if status >= 500:
                    raise LLMError(
                        "Groq server error. The service may be temporarily down.",
                        error_code="llm_server_error",
                        status_code=status,
                    ) from exc
                raise LLMError(
                    f"Groq API error (HTTP {status}): {exc}",
                    error_code="llm_error",
                    status_code=status,
                ) from exc

            except LLMError:
                raise  # already typed, let it propagate

            except Exception as exc:
                logger.exception(f"Unexpected error calling Groq: {exc}")
                raise LLMError(f"Unexpected error: {exc}", error_code="llm_error") from exc

        if last_exception:
            raise LLMUnavailable("Failed after retries.") from last_exception
        raise LLMError("Unknown error occurred.", error_code="llm_error")


def create_chat_client():
    return GroqChatClient() if LLM_CLOUD else OllamaChatClient()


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


async def validate_llm_connectivity() -> dict[str, Any]:
    """
    Validates LLM configuration and connectivity on startup.
    Returns a status dict with connectivity information.
    Does not raise — returns error details for logging.
    """
    result: dict[str, Any] = {
        "provider": "groq" if LLM_CLOUD else "ollama",
        "healthy": False,
        "error": None,
        "details": {},
    }

    try:
        client = create_chat_client()

        if LLM_CLOUD:
            result["details"]["model"] = GROQ_MODEL
            result["details"]["base_url"] = GROQ_BASE_URL
            result["details"]["api_key_configured"] = bool(GROQ_API_KEY)

            if not GROQ_API_KEY:
                result["error"] = "GROQ_API_KEY is not configured in .env file"
                logger.warning("Groq API key is missing. Please set GROQ_API_KEY in .env file.")
                return result
        else:
            result["details"]["model"] = OLLAMA_CHAT_MODEL
            result["details"]["base_url"] = OLLAMA_BASE_URL

        test_messages = [{"role": "user", "content": "hi"}]
        logger.info(f"Testing {result['provider']} connectivity via SDK...")

        response = await client.chat(test_messages, tools=None, temperature=0.2)

        if response.get("content") is not None:
            result["healthy"] = True
            logger.info(f" {result['provider'].capitalize()} LLM is healthy and responding")
        else:
            result["error"] = "LLM returned empty response"
            logger.warning(f" {result['provider'].capitalize()} returned empty response")

    except LLMError as exc:
        result["error"] = f"{exc.error_code}: {str(exc)}"
        result["details"]["error_code"] = exc.error_code
        result["details"]["status_code"] = exc.status_code
        logger.error(f" {result['provider'].capitalize()} configuration error: {exc}")

        if LLM_CLOUD and exc.error_code == "llm_auth":
            logger.error("   → Check your GROQ_API_KEY in .env file")
            logger.error("   → Get your API key from: https://console.groq.com/keys")

    except LLMUnavailable as exc:
        result["error"] = f"unavailable: {str(exc)}"
        result["details"]["error_code"] = exc.error_code
        logger.error(f" {result['provider'].capitalize()} is unavailable: {exc}")

        if not LLM_CLOUD:
            logger.error("   → Ensure Ollama is running: ollama serve")
        else:
            logger.error("   → Check your internet connection")
            logger.error("   → Groq may be experiencing issues")

    except Exception as exc:
        result["error"] = f"unexpected: {str(exc)}"
        logger.exception(f" Unexpected error validating {result['provider']} connectivity")

    return result

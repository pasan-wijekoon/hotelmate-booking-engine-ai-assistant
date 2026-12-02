"""
LLM client wrapper supporting chat completion, function/tool calling,
and test doubling via FakeChatClient.

Cloud provider: NVIDIA NIM (via OpenAI-compatible HTTP API)
"""

from typing import Any, AsyncIterator
import asyncio
import json
import logging
import httpx

from backend.config import (
    NVIDIA_API_KEY,
    NVIDIA_BASE_URL,
    NVIDIA_MODEL,
    LLM_MAX_RETRIES,
    LLM_RETRY_DELAY,
    LLM_CONNECT_TIMEOUT_SECONDS,
    LLM_READ_TIMEOUT_SECONDS,
)
from backend.observability.langfuse import record_generation, start_span, update_span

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


class NVIDIAChatClient:
    """Async chat client for NVIDIA's OpenAI-compatible API."""

    def __init__(
        self,
        model: str = NVIDIA_MODEL,
        api_key: str = NVIDIA_API_KEY,
        base_url: str = NVIDIA_BASE_URL,
        timeout: float | None = None,
        max_retries: int | None = None,
        retry_delay: float | None = None,
    ):
        self.model = model
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout or LLM_READ_TIMEOUT_SECONDS
        self.max_retries = max_retries if max_retries is not None else LLM_MAX_RETRIES
        self.retry_delay = retry_delay if retry_delay is not None else LLM_RETRY_DELAY
        self._http: httpx.AsyncClient | None = None
        self._http_loop: asyncio.AbstractEventLoop | None = None

    def _client(self) -> httpx.AsyncClient:
        """Reuse one keep-alive client: avoids a new TCP/TLS handshake on every ReAct step."""
        loop = asyncio.get_running_loop()
        if self._http is None or self._http.is_closed or self._http_loop is not loop:
            self._http = httpx.AsyncClient(
                limits=httpx.Limits(max_connections=10, max_keepalive_connections=5, keepalive_expiry=30.0),
            )
            self._http_loop = loop
        return self._http

    async def aclose(self) -> None:
        if self._http is not None and not self._http.is_closed:
            await self._http.aclose()
        self._http = None

    async def chat(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        temperature: float = 0.2,
        timeout: float | None = None,
        response_format: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Call the provider and record a privacy-filtered generation when traced."""
        started = asyncio.get_running_loop().time()
        with start_span("llm.chat", metadata={"model": self.model}) as span:
            try:
                response = await self._chat(
                    messages,
                    tools=tools,
                    temperature=temperature,
                    timeout=timeout,
                    response_format=response_format,
                )
            except Exception as exc:
                record_generation(
                    name="nvidia.chat.completions",
                    model=self.model,
                    input=messages,
                    output={"error": getattr(exc, "error_code", type(exc).__name__)},
                    metadata={
                        "duration_ms": round((asyncio.get_running_loop().time() - started) * 1000),
                    },
                    level="ERROR",
                    status_message=getattr(exc, "error_code", type(exc).__name__),
                )
                raise

            record_generation(
                name="nvidia.chat.completions",
                model=self.model,
                input=messages,
                output={
                    "role": response.get("role"),
                    "content": response.get("content"),
                    "tool_calls": response.get("tool_calls"),
                },
                usage=response.get("usage"),
                metadata={
                    "duration_ms": round((asyncio.get_running_loop().time() - started) * 1000),
                },
            )
            update_span(
                span,
                output={
                    "finish_reason": response.get("finish_reason"),
                    "tool_call_count": len(response.get("tool_calls") or []),
                },
            )
            return response

    async def _chat(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        temperature: float = 0.2,
        timeout: float | None = None,
        response_format: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """
        Sends a chat completion request via NVIDIA NIM.
        Returns OpenAI-style message dict: {"role": "assistant", "content": ..., "tool_calls": [...]}
        """
        last_exception = None

        for attempt in range(self.max_retries + 1):
            try:
                body: dict[str, Any] = {
                    "model": self.model,
                    "messages": messages,
                    "temperature": temperature,
                    "stream": False,
                }
                if tools:
                    body["tools"] = tools
                if response_format:
                    body["response_format"] = response_format

                request_timeout = httpx.Timeout(
                    connect=LLM_CONNECT_TIMEOUT_SECONDS,
                    read=min(LLM_READ_TIMEOUT_SECONDS, timeout or self.timeout),
                    write=10.0,
                    pool=5.0,
                )
                response = await self._client().post(
                    f"{self.base_url}/chat/completions",
                    headers={
                        "Authorization": f"Bearer {self.api_key}",
                        "Accept": "application/json",
                    },
                    json=body,
                    timeout=request_timeout,
                )

                if not response.is_success:
                    status = response.status_code
                    error_text = response.text[:500]
                    logger.error(f"NVIDIA API status error ({status}): {error_text}")
                    if status == 429 or status in (502, 503, 504):
                        if attempt < self.max_retries:
                            retry_after = response.headers.get("Retry-After")
                            try:
                                delay = min(float(retry_after), 5.0) if retry_after else self.retry_delay * (2 ** attempt)
                            except ValueError:  # Retry-After may be an HTTP-date
                                delay = self.retry_delay * (2 ** attempt)
                            await asyncio.sleep(delay)
                            continue
                    if status in (401, 403):
                        raise LLMError(
                            "NVIDIA authentication failed. Please check NVIDIA_API_KEY.",
                            error_code="llm_auth",
                            status_code=status,
                        )
                    if status == 429:
                        raise LLMError(
                            "NVIDIA rate limit exceeded. Please wait and try again.",
                            error_code="llm_rate_limit",
                            status_code=status,
                        )
                    if status >= 500:
                        raise LLMError(
                            "NVIDIA server error. The service may be temporarily down.",
                            error_code="llm_server_error",
                            status_code=status,
                        )
                    raise LLMError(
                        f"NVIDIA API error (HTTP {status}): {error_text}",
                        error_code="llm_error",
                        status_code=status,
                    )

                try:
                    payload = response.json()
                    message = payload["choices"][0]["message"]
                    tool_calls = message.get("tool_calls") or []
                    return {
                        "role": "assistant",
                        "content": message.get("content") or "",
                        "tool_calls": tool_calls,
                        "usage": payload.get("usage"),
                        # Log-only diagnostics; never copied into chat history or guest replies.
                        "reasoning": message.get("reasoning_content") or message.get("reasoning") or "",
                        "finish_reason": payload["choices"][0].get("finish_reason"),
                    }
                except (KeyError, IndexError, TypeError, ValueError) as exc:
                    logger.error(f"NVIDIA malformed response: {response.text[:500]}")
                    raise LLMError(
                        "NVIDIA returned malformed response.",
                        error_code="llm_malformed",
                    ) from exc

            except httpx.ReadTimeout as exc:
                raise LLMUnavailable("NVIDIA request timed out.") from exc
            except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
                last_exception = exc
                logger.warning(f"NVIDIA timeout on attempt {attempt + 1}/{self.max_retries + 1}")
                if attempt < self.max_retries:
                    await asyncio.sleep(self.retry_delay * (2 ** attempt))
                    continue
                raise LLMUnavailable("NVIDIA request timed out after retries.") from exc

            except httpx.RequestError as exc:
                last_exception = exc
                logger.warning(
                    f"NVIDIA connection error on attempt {attempt + 1}/{self.max_retries + 1}: {exc}"
                )
                if attempt < self.max_retries:
                    await asyncio.sleep(self.retry_delay * (2 ** attempt))
                    continue
                raise LLMUnavailable(f"Network error communicating with NVIDIA: {exc}") from exc

            except LLMError:
                raise  # already typed, let it propagate

            except Exception as exc:
                logger.exception("Unexpected error calling NVIDIA")
                raise LLMError(f"Unexpected error: {exc}", error_code="llm_error") from exc

        if last_exception:
            raise LLMUnavailable("Failed after retries.") from last_exception
        raise LLMError("Unknown error occurred.", error_code="llm_error")

    async def chat_stream(
        self,
        messages: list[dict[str, Any]],
        temperature: float = 0.2,
        timeout: float | None = None,
        response_format: dict[str, Any] | None = None,
    ) -> AsyncIterator[str]:
        """Stream a completion while recording its final output when traced."""
        started = asyncio.get_running_loop().time()
        chunks: list[str] = []
        with start_span("llm.chat.stream", metadata={"model": self.model}) as span:
            try:
                async for content in self._chat_stream(
                    messages,
                    temperature=temperature,
                    timeout=timeout,
                    response_format=response_format,
                ):
                    chunks.append(content)
                    yield content
            except Exception as exc:
                record_generation(
                    name="nvidia.chat.completions.stream",
                    model=self.model,
                    input=messages,
                    output={"error": getattr(exc, "error_code", type(exc).__name__)},
                    metadata={
                        "duration_ms": round((asyncio.get_running_loop().time() - started) * 1000),
                    },
                    level="ERROR",
                    status_message=getattr(exc, "error_code", type(exc).__name__),
                )
                raise
            record_generation(
                name="nvidia.chat.completions.stream",
                model=self.model,
                input=messages,
                output="".join(chunks),
                metadata={
                    "duration_ms": round((asyncio.get_running_loop().time() - started) * 1000),
                },
            )
            update_span(span, output={"streamed": True, "chunk_count": len(chunks)})

    async def _chat_stream(
        self,
        messages: list[dict[str, Any]],
        temperature: float = 0.2,
        timeout: float | None = None,
        response_format: dict[str, Any] | None = None,
    ) -> AsyncIterator[str]:
        """Yield OpenAI-compatible SSE content deltas as they arrive."""
        body: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "stream": True,
        }
        if response_format:
            body["response_format"] = response_format

        request_timeout = httpx.Timeout(
            connect=LLM_CONNECT_TIMEOUT_SECONDS,
            read=min(LLM_READ_TIMEOUT_SECONDS, timeout or self.timeout),
            write=10.0,
            pool=5.0,
        )
        async with self._client().stream(
            "POST",
            f"{self.base_url}/chat/completions",
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Accept": "text/event-stream",
            },
            json=body,
            timeout=request_timeout,
        ) as response:
            if not response.is_success:
                raise LLMError(
                    f"NVIDIA streamed API error (HTTP {response.status_code}).",
                    error_code="llm_error",
                    status_code=response.status_code,
                )
            async for line in response.aiter_lines():
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    break
                try:
                    payload = json.loads(data)
                    choice = payload["choices"][0]
                    delta = choice.get("delta") or choice.get("message") or {}
                    content = delta.get("content")
                    if content:
                        yield content
                except (KeyError, IndexError, TypeError, ValueError, json.JSONDecodeError):
                    continue


def create_chat_client():
    return NVIDIAChatClient()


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
        timeout: float | None = None,
        response_format: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        self.calls.append({
            "messages": messages,
            "tools": tools,
            "timeout": timeout,
            "response_format": response_format,
        })
        if not self.script:
            return {"role": "assistant", "content": "I am here to help you with your booking."}
        return self.script.pop(0)

    async def chat_stream(
        self,
        messages: list[dict[str, Any]],
        temperature: float = 0.2,
        timeout: float | None = None,
        response_format: dict[str, Any] | None = None,
    ) -> AsyncIterator[str]:
        response = await self.chat(
            messages,
            tools=None,
            temperature=temperature,
            timeout=timeout,
            response_format=response_format,
        )
        text = str(response.get("content") or "")
        for index in range(0, len(text), 20):
            yield text[index:index + 20]


async def validate_llm_connectivity() -> dict[str, Any]:
    """
    Validates LLM configuration and connectivity on startup.
    Returns a status dict with connectivity information.
    Does not raise — returns error details for logging.
    """
    result: dict[str, Any] = {
        "provider": "nvidia",
        "healthy": False,
        "error": None,
        "details": {},
    }

    try:
        client = create_chat_client()

        result["details"]["model"] = NVIDIA_MODEL
        result["details"]["base_url"] = NVIDIA_BASE_URL
        result["details"]["api_key_configured"] = bool(NVIDIA_API_KEY)

        if not NVIDIA_API_KEY:
            result["error"] = "NVIDIA_API_KEY is not configured in .env file"
            return result

        test_messages = [{"role": "user", "content": "hi"}]
        logger.info(f"Testing {result['provider']} connectivity")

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

        if exc.error_code == "llm_auth":
            logger.error("   → Check your NVIDIA_API_KEY in .env file")
            logger.error("   → Get an API key from: https://build.nvidia.com/")

    except LLMUnavailable as exc:
        result["error"] = f"unavailable: {str(exc)}"
        result["details"]["error_code"] = exc.error_code
        logger.error(f" {result['provider'].capitalize()} is unavailable: {exc}")

        logger.error("   → Check your internet connection")
        logger.error("   → NVIDIA NIM may be experiencing issues")

    except Exception as exc:
        result["error"] = f"unexpected: {str(exc)}"
        logger.exception(f" Unexpected error validating {result['provider']} connectivity")

    return result
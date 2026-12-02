"""Privacy-conscious Langfuse v2 tracing helpers."""

from contextlib import contextmanager
from contextvars import ContextVar
import logging
import re
from collections.abc import Iterator, Mapping
from typing import Any

from langfuse import Langfuse, propagate_attributes

from backend.config import (
    LANGFUSE_BASE_URL,
    LANGFUSE_ENABLED as _CONFIG_LANGFUSE_ENABLED,
    LANGFUSE_PUBLIC_KEY,
    LANGFUSE_SECRET_KEY,
)
from backend.governance.masking import mask_all_sensitive

logger = logging.getLogger(__name__)

LANGFUSE_ENABLED = _CONFIG_LANGFUSE_ENABLED
_client: Langfuse | Any | None = None
_client_initialized = False
_active_observation: ContextVar[Any | None] = ContextVar(
    "langfuse_active_observation",
    default=None,
)

_EMAIL_PATTERN = re.compile(
    r"(?i)\b[A-Z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Z0-9](?:[A-Z0-9-]{0,61}[A-Z0-9])?"
    r"(?:\.[A-Z0-9](?:[A-Z0-9-]{0,61}[A-Z0-9])?)+\b"
)
_CARD_NUMBER_PATTERN = re.compile(r"\b(?:\d[ -]*?){13,19}\b")
_SECRET_ASSIGNMENT_PATTERN = re.compile(
    r"""(?ix)
    (\b(?:api[_ -]?key|access[_ -]?token|authorization|password|secret(?:[_ -]?key)?|
    payment[_ -]?url|payment[_ -]?token|checkout[_ -]?url|redirect[_ -]?url|
    guest[_ -]?(?:name|email|phone)|email(?:[_ -]?address)?|phone(?:[_ -]?number)?|
    full[_ -]?name|first[_ -]?name|last[_ -]?name)\b["']?\s*[:=]\s*)
    (?:"[^"]*"|'[^']*'|[^\s,;}\]]+)
    """
)
_BEARER_PATTERN = re.compile(r"(?i)\b(?:bearer|basic)\s+[A-Z0-9._~+/-]+=*")
_SENSITIVE_KEYS = {
    "api_key",
    "access_token",
    "authorization",
    "card",
    "card_number",
    "checkout_url",
    "cookie",
    "cvv",
    "cvc",
    "email",
    "email_address",
    "first_name",
    "full_name",
    "guest_email",
    "guest_name",
    "guest_phone",
    "guest_phone_number",
    "last_name",
    "mobile_number",
    "name",
    "password",
    "payment",
    "payment_reference",
    "payment_token",
    "payment_url",
    "phone",
    "phone_number",
    "redirect_url",
    "secret",
    "secret_key",
    "token",
}


def _sanitize(value: Any, key: str | None = None) -> Any:
    if key is not None:
        normalized_key = re.sub(r"(?<!^)(?=[A-Z])", "_", key).lower().replace("-", "_")
        if normalized_key in _SENSITIVE_KEYS:
            return "[REDACTED]"
    if isinstance(value, Mapping):
        return {str(item_key): _sanitize(item_value, str(item_key)) for item_key, item_value in value.items()}
    if isinstance(value, (list, tuple)):
        return [_sanitize(item) for item in value]
    if isinstance(value, str):
        sanitized = mask_all_sensitive(_CARD_NUMBER_PATTERN.sub("[REDACTED_CARD]", value))
        sanitized = _EMAIL_PATTERN.sub("[REDACTED_EMAIL]", sanitized)
        sanitized = _BEARER_PATTERN.sub("[REDACTED]", sanitized)
        return _SECRET_ASSIGNMENT_PATTERN.sub(r"\1[REDACTED]", sanitized)
    if value is None or isinstance(value, (bool, int, float)):
        return value
    return _sanitize(str(value), key)


def _log_failure(operation: str, exc: Exception) -> None:
    logger.warning("Langfuse %s failed (%s).", operation, type(exc).__name__, exc_info=True)


def get_langfuse_client() -> Any | None:
    """Create the SDK client on first use; disabled or incomplete configuration is a no-op."""
    global _client, _client_initialized
    if not LANGFUSE_ENABLED:
        return None
    if _client_initialized:
        return _client

    _client_initialized = True
    if not LANGFUSE_PUBLIC_KEY or not LANGFUSE_SECRET_KEY:
        logger.warning(
            "Langfuse is enabled but LANGFUSE_PUBLIC_KEY or LANGFUSE_SECRET_KEY is missing."
        )
        return None

    try:
        _client = Langfuse(
            public_key=LANGFUSE_PUBLIC_KEY,
            secret_key=LANGFUSE_SECRET_KEY,
            base_url=LANGFUSE_BASE_URL,
            tracing_enabled=True,
        )
    except Exception as exc:
        _client = None
        _log_failure("client initialization", exc)
    return _client


@contextmanager
def start_trace(
    name: str,
    *,
    session_id: str | None = None,
    input: Any = None,
    metadata: dict[str, Any] | None = None,
    user_id: str | None = None,
) -> Iterator[Any | None]:
    """Start a root OpenTelemetry observation with propagated trace attributes."""
    client = get_langfuse_client()
    if client is None:
        yield None
        return

    safe_metadata = _sanitize(metadata) or {}
    propagated_metadata = {
        str(key): str(value)[:200]
        for key, value in safe_metadata.items()
        if value is not None
    }
    trace_attributes: dict[str, Any] = {
        "trace_name": name,
        "metadata": propagated_metadata,
    }
    if session_id is not None:
        trace_attributes["session_id"] = session_id
    if user_id is not None:
        trace_attributes["user_id"] = user_id

    body_exception = False
    yielded_observation = False
    try:
        with propagate_attributes(**trace_attributes):
            with client.start_as_current_observation(
                as_type="span",
                name=name,
                input=_sanitize(input),
                metadata=safe_metadata,
            ) as trace:
                token = _active_observation.set(trace)
                try:
                    yielded_observation = True
                    yield trace
                except Exception as exc:
                    body_exception = True
                    record_event(
                        "trace.error",
                        level="ERROR",
                        metadata={"error_type": type(exc).__name__},
                    )
                    raise
                finally:
                    _active_observation.reset(token)
    except Exception as exc:
        if body_exception:
            raise
        _log_failure("trace lifecycle", exc)
        if not yielded_observation:
            yield None


@contextmanager
def start_span(
    name: str,
    *,
    input: Any = None,
    metadata: dict[str, Any] | None = None,
) -> Iterator[Any | None]:
    """Start an OpenTelemetry span under the current Langfuse trace."""
    if _active_observation.get() is None:
        yield None
        return

    client = get_langfuse_client()
    if client is None:
        yield None
        return

    body_exception = False
    yielded_observation = False
    try:
        with client.start_as_current_observation(
            as_type="span",
            name=name,
            input=_sanitize(input),
            metadata=_sanitize(metadata),
        ) as span:
            token = _active_observation.set(span)
            try:
                yielded_observation = True
                yield span
            except Exception as exc:
                body_exception = True
                update_span(span, level="ERROR", status_message=type(exc).__name__)
                raise
            finally:
                _active_observation.reset(token)
    except Exception as exc:
        if body_exception:
            raise
        _log_failure("span lifecycle", exc)
        if not yielded_observation:
            yield None


def record_generation(
    *,
    name: str,
    model: str,
    input: Any,
    output: Any,
    usage: dict[str, Any] | None = None,
    metadata: dict[str, Any] | None = None,
    level: str | None = None,
    status_message: str | None = None,
) -> None:
    """Create and complete a generation under the active observation."""
    if _active_observation.get() is None:
        return
    client = get_langfuse_client()
    if client is None:
        return

    raw_usage = _sanitize(usage) or {}
    usage_details: dict[str, int] = {}
    if isinstance(raw_usage, Mapping):
        for source, target in (
            ("prompt_tokens", "input"),
            ("completion_tokens", "output"),
            ("total_tokens", "total"),
            ("input", "input"),
            ("output", "output"),
            ("total", "total"),
        ):
            value = raw_usage.get(source)
            if isinstance(value, int) and not isinstance(value, bool):
                usage_details[target] = value
    try:
        with client.start_as_current_observation(
            as_type="generation",
            name=name,
            model=model,
            input=_sanitize(input),
            metadata=_sanitize(metadata),
        ) as generation:
            update: dict[str, Any] = {"output": _sanitize(output)}
            if usage_details:
                update["usage_details"] = usage_details
            if level is not None:
                update["level"] = level
            if status_message is not None:
                update["status_message"] = status_message
            generation.update(**update)
    except Exception as exc:
        _log_failure("generation recording", exc)


def record_event(
    name: str,
    *,
    input: Any = None,
    metadata: dict[str, Any] | None = None,
    level: str | None = None,
) -> None:
    """Record an event as a short-lived span under the active observation."""
    if _active_observation.get() is None:
        return
    client = get_langfuse_client()
    if client is None:
        return
    try:
        kwargs: dict[str, Any] = {}
        if level is not None:
            kwargs["level"] = level
        event = client.start_observation(
            as_type="span",
            name=name,
            input=_sanitize(input),
            metadata=_sanitize(metadata),
            **kwargs,
        )
        event.end()
    except Exception as exc:
        _log_failure("event recording", exc)


def update_span(span: Any | None, **values: Any) -> None:
    """Update an observation without allowing telemetry errors to affect the run."""
    if span is None:
        return
    try:
        span.update(**{key: _sanitize(value) for key, value in values.items()})
    except Exception as exc:
        _log_failure("observation update", exc)


def flush_langfuse() -> None:
    client = _client
    if client is None:
        return
    try:
        client.flush()
    except Exception as exc:
        _log_failure("flush", exc)


def shutdown_langfuse() -> None:
    global _client, _client_initialized
    client = _client
    if client is None:
        return
    try:
        client.shutdown()
    except Exception as exc:
        _log_failure("shutdown", exc)
    finally:
        _client = None
        _client_initialized = False
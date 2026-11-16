import logging
import httpx

from backend.config import OPENROUTER_API_KEY, OPENROUTER_MODEL

logger = logging.getLogger(__name__)

OPENROUTER_API_URL = "https://openrouter.ai/api/v1/chat/completions"
MAX_HISTORY_MESSAGES = 20


class OpenRouterConfigurationError(Exception):
    pass


class OpenRouterProviderError(Exception):
    pass


async def generate_openrouter_reply(
    messages: list[dict[str, str]],
) -> str:
    if not OPENROUTER_API_KEY:
        raise OpenRouterConfigurationError("OpenRouter is not configured.")

    request_body = {
        "model": OPENROUTER_MODEL,
        "messages": [
            {
                "role": "system",
                "content": (
                    "You are HotelMate, a helpful hotel booking assistant. "
                    "Answer clearly and politely. Do not invent hotel-specific "
                    "policies, prices, availability, or booking details; ask the "
                    "guest to contact the hotel when those facts are needed."
                ),
            },
            *[
                {
                    "role": "assistant" if message["role"] == "model" else "user",
                    "content": message["content"],
                }
                for message in messages[-MAX_HISTORY_MESSAGES:]
            ],
        ],
        "temperature": 0.4,
    }

    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(
                OPENROUTER_API_URL,
                headers={"Authorization": f"Bearer {OPENROUTER_API_KEY}"},
                json=request_body,
            )
        response.raise_for_status()
        data = response.json()
        if not isinstance(data, dict):
            raise OpenRouterProviderError("OpenRouter returned an invalid response.")
        choices = data.get("choices")
        if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
            raise OpenRouterProviderError("OpenRouter returned an invalid response.")
        message = choices[0].get("message")
        if not isinstance(message, dict) or not isinstance(message.get("content"), str):
            raise OpenRouterProviderError("OpenRouter returned an invalid response.")
        text = message["content"].strip()
        if not text:
            raise OpenRouterProviderError("OpenRouter returned an empty response.")
        return text
    except OpenRouterProviderError:
        raise
    except (httpx.HTTPError, ValueError) as exc:
        logger.exception("OpenRouter chat request failed.")
        raise OpenRouterProviderError("could not generate a response.") from exc

import logging
import httpx

from backend.config import GOOGLE_API_KEY, GOOGLE_MODEL

logger = logging.getLogger(__name__)

GEMINI_API_BASE_URL = "https://generativelanguage.googleapis.com/v1beta"
MAX_HISTORY_MESSAGES = 20


class GeminiConfigurationError(Exception):
    pass


class GeminiProviderError(Exception):
    pass


async def generate_gemini_reply(
    messages: list[dict[str, str]],
) -> str:
    if not GOOGLE_API_KEY:
        raise GeminiConfigurationError("Gemini is not configured.")

    contents = [
        {"role": message["role"], "parts": [{"text": message["content"]}]}
        for message in messages[-MAX_HISTORY_MESSAGES:]
    ]
    request_body = {
        "system_instruction": {
            "parts": [{
                "text": (
                    "You are HotelMate, a helpful hotel booking assistant. "
                    "Answer clearly and politely. Do not invent hotel-specific "
                    "policies, prices, availability, or booking details; ask the "
                    "guest to contact the hotel when those facts are needed."
                )
            }]
        },
        "contents": contents,
        "generationConfig": {"temperature": 0.4},
    }

    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(
                f"{GEMINI_API_BASE_URL}/models/{GOOGLE_MODEL}:generateContent",
                headers={"x-goog-api-key": GOOGLE_API_KEY},
                json=request_body,
            )
        response.raise_for_status()
        data = response.json()
        if not isinstance(data, dict):
            raise GeminiProviderError("Gemini returned an invalid response.")
        text_parts = []
        candidates = data.get("candidates")
        if isinstance(candidates, list):
            for candidate in candidates:
                if not isinstance(candidate, dict):
                    continue
                content = candidate.get("content")
                if not isinstance(content, dict):
                    continue
                parts = content.get("parts")
                if isinstance(parts, list):
                    text_parts.extend(
                        part["text"]
                        for part in parts
                        if isinstance(part, dict) and isinstance(part.get("text"), str)
                    )
        text = "".join(text_parts).strip()
        if not text:
            raise GeminiProviderError("Gemini returned an empty response.")
        return text
    except GeminiProviderError:
        raise
    except (httpx.HTTPError, ValueError) as exc:
        logger.exception("Gemini chat request failed.")
        raise GeminiProviderError("Gemini could not generate a response.") from exc

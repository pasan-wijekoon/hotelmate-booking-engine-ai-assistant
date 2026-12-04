"""
Hotel Information tools bound to SessionContext.
Uses the Hybrid Retriever to ground answers in approved hotel knowledge.
"""

import logging
from typing import Any

from backend.rag.retriever import search_hotel_information
from backend.tools.default_agent_tools.common import (
    SessionContext,
    ToolDefinition,
    error_envelope,
    success_envelope,
)

logger = logging.getLogger(__name__)


def build_tools(ctx: SessionContext) -> list[ToolDefinition]:
    """Build context-bound hotel information tools."""
    hotel_id = ctx.hotel_id
    default_lang = ctx.language

    async def search_information(
        query: str | None = None,
        language: str | None = None,
        task: str | None = None,
        inputs: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Search approved hotel documents """
        if query is None:
            query = task or (inputs or {}).get("query")
        clean_query = query.strip() if query else ""
        if not clean_query:
            return error_envelope("invalid_query", "Query cannot be empty.")

        search_lang = (language.strip() if language and language.strip() else default_lang)
        try:
            hits = await search_hotel_information(
                hotel_id=hotel_id,
                query=clean_query,
                language=search_lang,
                limit=4,
            )
        except Exception:
            logger.exception("Hotel information retrieval failed")
            return error_envelope(
                "retrieval_failed",
                "Hotel information could not be retrieved. Please try again later.",
                kind="transient",
                retryable=True,
            )

        if not hits:
            return success_envelope(data={
                "found": False,
                "message": (
                    "No matching verified hotel information found. "
                    "Please contact the front desk for assistance."
                ),
                "snippets": [],
            })

        # Ensure snippets have normalized structure
        normalized_snippets = []
        for hit in hits:
            normalized_snippets.append({
                "text": hit.get("text", ""),
                "source_id": hit.get("source_id") or hit.get("id"),
                "language": hit.get("language", search_lang),
                "score": hit.get("score"),
                "title": hit.get("title"),
            })

        return success_envelope(data={
            "found": True,
            "count": len(normalized_snippets),
            "snippets": normalized_snippets,
        })

    return [
        ToolDefinition(
            name="search_hotel_information",
            description=(
                "Searches approved hotel documents for check-in/out times, pool/spa rules, "
                "policies, location, dining, and facilities. "
                "Inputs: query (str), language (optional str). "
                "Output: verified snippets with source details, or a 'not found' result."
            ),
            fn=search_information,
        ),
    ]

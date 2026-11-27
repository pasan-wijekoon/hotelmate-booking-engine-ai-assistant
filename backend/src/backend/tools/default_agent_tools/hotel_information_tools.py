"""
Hotel Information tools bound to SessionContext.
Uses the Hybrid Retriever to ground answers in approved hotel knowledge.
"""

from typing import Any

from backend.rag.retriever import search_hotel_information
from backend.tools.default_agent_tools.common import (
    SessionContext,
    ToolDefinition,
    error_envelope,
    success_envelope,
)


def build_tools(ctx: SessionContext) -> list[ToolDefinition]:
    """Build context-bound hotel information tools."""
    hotel_id = ctx.hotel_id
    default_lang = ctx.language

    async def search_information(
        query: str,
        language: str | None = None,
    ) -> dict[str, Any]:
        """Search approved hotel documents for policies, facilities, and amenities."""
        if not query or not query.strip():
            return error_envelope("invalid_query", "Query cannot be empty.")

        search_lang = language or default_lang
        try:
            hits = await search_hotel_information(
                hotel_id=hotel_id,
                query=query.strip(),
                language=search_lang,
                limit=4,
            )
        except Exception as exc:
            return error_envelope("retrieval_failed", str(exc), kind="transient", retryable=True)

        if not hits:
            return success_envelope(data={
                "found": False,
                "message": (
                    "No matching verified hotel information found. "
                    "Please contact the front desk for assistance."
                ),
                "snippets": [],
            })

        return success_envelope(data={
            "found": True,
            "count": len(hits),
            "snippets": hits,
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

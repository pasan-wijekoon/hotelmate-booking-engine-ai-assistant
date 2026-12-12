"""Per-hotel PMS API override resolution (E11-T01..T08, D-137)."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol

from backend.core.context import get_optional_session_context
from backend.data.models import PmsApiConfig
from backend.data.repository import ScopedRepository
from backend.gateway import Helper


@dataclass(frozen=True, slots=True)
class PmsApiOverride:
    helper: Helper
    method: str | None = None
    path: str | None = None
    query_template: Mapping[str, Any] = field(default_factory=dict)
    body_template: Mapping[str, Any] | None = None
    version: int = 1


class PmsOverrideResolver(Protocol):
    async def resolve(self, hotel_id: int, helper: Helper) -> PmsApiOverride | None: ...


class NoOpOverrideResolver:
    async def resolve(self, hotel_id: int, helper: Helper) -> PmsApiOverride | None:
        return None


class RepositoryOverrideResolver:
    """Reads live `pms_api_configs` via ScopedRepository (no raw collection handle)."""

    async def resolve(self, hotel_id: int, helper: Helper) -> PmsApiOverride | None:
        context = get_optional_session_context()
        if context is None or context.hotel_id != hotel_id:
            return None
        repo = ScopedRepository(context)
        config = await repo.find_one(PmsApiConfig, is_live=True)
        if config is None or not isinstance(config.payload, Mapping):
            return None
        helpers_map = config.payload.get("helpers")
        if not isinstance(helpers_map, Mapping):
            return None
        entry = helpers_map.get(str(int(helper))) or helpers_map.get(helper.name)
        if not isinstance(entry, Mapping):
            return None
        return PmsApiOverride(
            helper=helper,
            method=entry.get("method"),
            path=entry.get("path"),
            query_template=dict(entry.get("query_template") or {}),
            body_template=(
                dict(entry["body_template"])
                if isinstance(entry.get("body_template"), Mapping)
                else None
            ),
            version=config.version,
        )

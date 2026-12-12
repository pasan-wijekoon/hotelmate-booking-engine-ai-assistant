"""Per-hotel PMS API override resolution and versioning (E11-T01..T08, D-137)."""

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
    enabled: bool = True
    method: str | None = None
    path: str | None = None
    query_template: Mapping[str, Any] = field(default_factory=dict)
    body_template: Mapping[str, Any] | None = None
    version: int = 1


def render_template(value: Any, variables: Mapping[str, Any]) -> Any:
    """Recursively substitute `{var}` / `{{var}}` tokens in override templates."""
    if isinstance(value, str):
        stripped = value.strip()
        for key, replacement in variables.items():
            if stripped in (f"{{{key}}}", f"{{{{{key}}}}}"):
                return replacement
        rendered = value
        for key, replacement in variables.items():
            if replacement is None:
                continue
            rendered = rendered.replace(f"{{{{{key}}}}}", str(replacement))
            rendered = rendered.replace(f"{{{key}}}", str(replacement))
        return rendered
    if isinstance(value, Mapping):
        return {k: render_template(v, variables) for k, v in value.items()}
    if isinstance(value, list):
        return [render_template(item, variables) for item in value]
    return value


class PmsOverrideResolver(Protocol):
    async def resolve(self, hotel_id: int, helper: Helper) -> PmsApiOverride | None: ...


class NoOpOverrideResolver:
    async def resolve(self, hotel_id: int, helper: Helper) -> PmsApiOverride | None:
        return None


def _parse_override_entry(
    helper: Helper, entry: Mapping[str, Any], version: int
) -> PmsApiOverride | None:
    if entry.get("enabled", True) is False:
        return None
    method = entry.get("method")
    path = entry.get("path")
    query_template = entry.get("query_template") or {}
    body_template = entry.get("body_template")
    return PmsApiOverride(
        helper=helper,
        enabled=True,
        method=str(method).upper() if method else None,
        path=str(path) if path else None,
        query_template=dict(query_template) if isinstance(query_template, Mapping) else {},
        body_template=(
            dict(body_template) if isinstance(body_template, Mapping) else None
        ),
        version=version,
    )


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
        return _parse_override_entry(helper, entry, config.version)


class PmsOverrideService:
    """Versioned management of per-hotel PMS API overrides (E11-T02..T07)."""

    def __init__(self, repo: ScopedRepository):
        self.repo = repo

    async def list_versions(self) -> list[PmsApiConfig]:
        docs = await self.repo.find_many(PmsApiConfig)
        return sorted(docs, key=lambda d: d.version, reverse=True)

    async def get_live_config(self) -> PmsApiConfig | None:
        return await self.repo.find_one(PmsApiConfig, is_live=True)

    async def save_config(
        self,
        helpers_payload: Mapping[str, Mapping[str, Any]],
        *,
        activate: bool = False,
    ) -> PmsApiConfig:
        existing = await self.list_versions()
        next_version = (existing[0].version + 1) if existing else 1
        if activate:
            await self._deactivate_live(existing)
        doc = PmsApiConfig(
            hotel_id=self.repo.hotel_id,
            version=next_version,
            payload={"helpers": {str(k): dict(v) for k, v in helpers_payload.items()}},
            is_live=activate,
        )
        return await self.repo.insert(doc)

    async def activate_version(self, version: int) -> PmsApiConfig | None:
        versions = await self.list_versions()
        target = next((v for v in versions if v.version == version), None)
        if target is None:
            return None
        await self._deactivate_live(versions, except_version=version)
        if not target.is_live:
            target.is_live = True
            await self.repo.save(target)
        return target

    async def rollback_version(self, version: int) -> PmsApiConfig | None:
        return await self.activate_version(version)

    async def reset_helper(self, helper: Helper) -> PmsApiConfig:
        live = await self.get_live_config()
        helpers_map: dict[str, dict[str, Any]] = {}
        if live is not None and isinstance(live.payload, Mapping):
            raw_helpers = live.payload.get("helpers")
            if isinstance(raw_helpers, Mapping):
                for key, val in raw_helpers.items():
                    if key not in (str(int(helper)), helper.name) and isinstance(val, Mapping):
                        helpers_map[str(key)] = dict(val)
        return await self.save_config(helpers_map, activate=True)

    async def _deactivate_live(
        self, versions: list[PmsApiConfig], *, except_version: int | None = None
    ) -> None:
        for cfg in versions:
            if cfg.is_live and cfg.version != except_version:
                cfg.is_live = False
                await self.repo.save(cfg)

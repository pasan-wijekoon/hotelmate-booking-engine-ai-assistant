"""SuperAdmin-only per-hotel PMS API override management (E11-T01..T08, D-137)."""

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field

from backend.api.control import get_control_principal
from backend.core.context import normalize_hotel_id, session_context
from backend.data.models import ControlSession
from backend.data.repository import ScopedRepository
from backend.gateway import Helper
from backend.helpers.overrides import PmsOverrideService, render_template

router = APIRouter(prefix="/control/pms-overrides", tags=["pms-overrides"])

DEFAULT_HELPER_SPECS: dict[int, tuple[str, str]] = {
    int(Helper.HOTEL_PROFILE): ("GET", "/api/ibe/hotels/by-guid/{hotelGuid}"),
    int(Helper.IBE_CONFIG): ("GET", "/api/ibeconfig/hotel/{hotelId}"),
    int(Helper.ROOM_TYPES): ("GET", "/api/hotelroomtype/hotel/guid/{hotelGuid}"),
    int(Helper.ROOM_AVAILABILITY): ("GET", "/api/ibe/room-type-availability"),
    int(Helper.MIN_STAY): ("GET", "/api/minstay"),
    int(Helper.RATE_PLANS): ("GET", "/api/hotelrateplans/hotel/guid/{hotelGuid}"),
    int(Helper.MEAL_PLANS_AND_COUNTRIES): ("GET", "/api/mealplan"),
    int(Helper.CALCULATE_RATE): ("GET", "/api/hotelrateplans/calculate-rate"),
    int(Helper.PACKAGES): ("GET", "/api/package"),
    int(Helper.EXCHANGE_RATE): ("GET", "/api/currency/exchange-rate"),
    int(Helper.CREATE_RESERVATION): ("POST", "/api/reservation/booking-feed"),
    int(Helper.CREATE_PAYMENT_SESSION): ("POST", "/api/payplus/payment-session"),
    int(Helper.SEND_EMAIL): ("POST", "/api/email/send"),
    int(Helper.SET_RESERVATION_PAID): ("PATCH", "/api/reservation/{reservationId}/status"),
    int(Helper.POST_CHARGE): ("POST", "/api/reservation/post-charges"),
}


def require_superadmin(
    principal: ControlSession = Depends(get_control_principal),
) -> ControlSession:
    """Enforce E11-T01: only SuperAdmin may view or manage PMS API overrides."""
    if principal.role != "superadmin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="superadmin role required for PMS API overrides",
        )
    return principal


def _parse_helper(helper_key: str) -> Helper:
    if helper_key.isdigit():
        try:
            return Helper(int(helper_key))
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"unknown helper {helper_key}",
            ) from exc
    try:
        return Helper[helper_key.upper()]
    except KeyError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"unknown helper {helper_key}",
        ) from exc


class HelperOverrideEntry(BaseModel):
    enabled: bool = True
    method: str | None = Field(default=None, max_length=16)
    path: str | None = Field(default=None, max_length=512)
    query_template: dict[str, Any] = Field(default_factory=dict)
    body_template: dict[str, Any] | None = None


class SaveOverridesRequest(BaseModel):
    helpers: dict[str, HelperOverrideEntry] = Field(default_factory=dict)
    activate: bool = False


class TestOverrideRequest(BaseModel):
    override: HelperOverrideEntry | None = None
    sample_variables: dict[str, Any] = Field(default_factory=dict)


@router.get("/{hotel_id}")
async def get_hotel_overrides(
    hotel_id: int,
    overridden_only: bool = Query(default=False),
    _principal: ControlSession = Depends(require_superadmin),
) -> dict[str, Any]:
    hid = normalize_hotel_id(hotel_id)
    with session_context(hotel_id=hid, session_id="control-overrides") as ctx:
        service = PmsOverrideService(ScopedRepository(ctx))
        versions = await service.list_versions()
        live = next((v for v in versions if v.is_live), None)
        live_helpers = (
            live.payload.get("helpers", {})
            if live and isinstance(live.payload, dict)
            else {}
        )
        items = []
        for helper_num, (default_method, default_path) in sorted(DEFAULT_HELPER_SPECS.items()):
            helper = Helper(helper_num)
            override = live_helpers.get(str(helper_num)) or live_helpers.get(helper.name)
            is_overridden = isinstance(override, dict) and override.get("enabled", True) is not False
            if overridden_only and not is_overridden:
                continue
            items.append(
                {
                    "helper_id": helper_num,
                    "helper_name": helper.name,
                    "default_method": default_method,
                    "default_path": default_path,
                    "override": override,
                    "is_overridden": is_overridden,
                }
            )
        return {
            "hotel_id": hid,
            "live_version": live.version if live else None,
            "helpers": items,
            "versions": [
                {"version": v.version, "is_live": v.is_live, "created_at": v.created_at}
                for v in versions
            ],
        }


@router.put("/{hotel_id}")
async def save_hotel_overrides(
    hotel_id: int,
    payload: SaveOverridesRequest,
    _principal: ControlSession = Depends(require_superadmin),
) -> dict[str, Any]:
    hid = normalize_hotel_id(hotel_id)
    normalized: dict[str, dict[str, Any]] = {}
    for key, entry in payload.helpers.items():
        helper = _parse_helper(key)
        normalized[str(int(helper))] = entry.model_dump()
    with session_context(hotel_id=hid, session_id="control-overrides") as ctx:
        service = PmsOverrideService(ScopedRepository(ctx))
        created = await service.save_config(normalized, activate=payload.activate)
        return {
            "hotel_id": hid,
            "version": created.version,
            "is_live": created.is_live,
            "helpers": created.payload.get("helpers", {}),
        }


@router.post("/{hotel_id}/activate/{version}")
async def activate_override_version(
    hotel_id: int,
    version: int,
    _principal: ControlSession = Depends(require_superadmin),
) -> dict[str, Any]:
    hid = normalize_hotel_id(hotel_id)
    with session_context(hotel_id=hid, session_id="control-overrides") as ctx:
        service = PmsOverrideService(ScopedRepository(ctx))
        updated = await service.activate_version(version)
        if updated is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"version {version} not found",
            )
        return {"hotel_id": hid, "version": updated.version, "is_live": updated.is_live}


@router.post("/{hotel_id}/rollback/{version}")
async def rollback_override_version(
    hotel_id: int,
    version: int,
    _principal: ControlSession = Depends(require_superadmin),
) -> dict[str, Any]:
    return await activate_override_version(hotel_id, version, _principal)


@router.post("/{hotel_id}/reset/{helper_key}")
async def reset_helper_override(
    hotel_id: int,
    helper_key: str,
    _principal: ControlSession = Depends(require_superadmin),
) -> dict[str, Any]:
    hid = normalize_hotel_id(hotel_id)
    helper = _parse_helper(helper_key)
    with session_context(hotel_id=hid, session_id="control-overrides") as ctx:
        service = PmsOverrideService(ScopedRepository(ctx))
        created = await service.reset_helper(helper)
        return {
            "hotel_id": hid,
            "reset_helper": helper.name,
            "version": created.version,
            "is_live": created.is_live,
        }


@router.post("/{hotel_id}/test/{helper_key}")
async def test_helper_override(
    hotel_id: int,
    helper_key: str,
    payload: TestOverrideRequest,
    request: Request,
    _principal: ControlSession = Depends(require_superadmin),
) -> dict[str, Any]:
    """Dry-run/sandbox test of a per-hotel override configuration (E11-T04, E11-T08)."""
    hid = normalize_hotel_id(hotel_id)
    helper = _parse_helper(helper_key)
    default_method, default_path = DEFAULT_HELPER_SPECS.get(
        int(helper), ("GET", "/")
    )
    with session_context(hotel_id=hid, session_id="control-override-test") as ctx:
        entry = payload.override
        if entry is None:
            service = PmsOverrideService(ScopedRepository(ctx))
            live = await service.get_live_config()
            raw_map = (
                live.payload.get("helpers", {})
                if live and isinstance(live.payload, dict)
                else {}
            )
            raw_entry = raw_map.get(str(int(helper))) or raw_map.get(helper.name)
            entry = (
                HelperOverrideEntry(**raw_entry)
                if isinstance(raw_entry, dict)
                else HelperOverrideEntry()
            )
        variables = {
            "hotelId": ctx.hotel_id,
            "hotel_id": ctx.hotel_id,
            "sessionId": ctx.session_id,
            **payload.sample_variables,
        }
        method = (entry.method or default_method).upper() if entry.enabled else default_method
        path = (entry.path or default_path) if entry.enabled else default_path
        query = (
            render_template(entry.query_template, variables)
            if entry.enabled
            else {}
        )
        body = (
            render_template(entry.body_template, variables)
            if entry.enabled and entry.body_template is not None
            else None
        )
        return {
            "hotel_id": hid,
            "helper": helper.name,
            "enabled": entry.enabled,
            "resolved_method": method,
            "resolved_path": path,
            "resolved_query": query,
            "resolved_body": body,
            "sandbox_scoped": True,
        }

"""Hotel-package discovery and guest-selection tools."""

from typing import Any

from backend.service.pms_client import PmsClient, default_pms_client, PmsError
from backend.tools.default_agent_tools.common import (
    SessionContext,
    ToolDefinition,
    error_envelope,
    success_envelope,
    validate_positive_int,
)


def _rows(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        return [row for row in payload if isinstance(row, dict)]
    if isinstance(payload, dict):
        for key in ("items", "data", "result", "results", "value", "$values"):
            if isinstance(payload.get(key), list):
                return [row for row in payload[key] if isinstance(row, dict)]
        return [payload]
    return []


def _package_id(row: dict[str, Any]) -> int | None:
    value = row.get("packageID", row.get("packageId", row.get("id")))
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else None


async def fetch_hotel_packages(
    hotel_id: int,
    package_type: str | None = None,
    pms: PmsClient | None = None,
) -> list[dict[str, Any]]:
    validate_positive_int(hotel_id, "hotel_id")
    client = pms or default_pms_client
    result = await client.get_packages(hotel_id, package_type)
    return _rows(result)


def _normalize_package(row: dict[str, Any]) -> dict[str, Any]:
    package_id = _package_id(row)
    if package_id is None:
        raise ValueError("PMS package is missing a valid package ID.")
    price = row.get("price", row.get("packagePrice"))
    if isinstance(price, bool) or not isinstance(price, (int, float, str)):
        raise ValueError("PMS package is missing a valid price.")
    return {
        "package_id": package_id,
        "name": row.get("packageName") or row.get("name") or row.get("packageCode") or f"Package {package_id}",
        "code": row.get("packageCode") or row.get("code"),
        "package_type": row.get("packageType"),
        "description": row.get("description"),
        "price": price,
        "currency": row.get("currencyCode") or row.get("currency"),
        "minimum_stay": row.get("minStay", row.get("minimumStay", 0)),
    }


async def offer_hotel_packages(
    hotel_id: int,
    stay_nights: int | None = None,
    package_type: str | None = None,
    pms: PmsClient | None = None,
) -> dict[str, Any]:
    try:
        validate_positive_int(hotel_id, "hotel_id")
        if stay_nights is not None:
            validate_positive_int(stay_nights, "stay_nights")
        rows = await fetch_hotel_packages(hotel_id, package_type, pms=pms)
        offers = []
        for row in rows:
            row_hotel = row.get("hotelId", row.get("hotelID"))
            if isinstance(row_hotel, int) and row_hotel != hotel_id:
                continue
            if row.get("finAct") is True or row.get("isActive") is False:
                continue
            normalized = _normalize_package(row)
            minimum = normalized["minimum_stay"]
            if isinstance(minimum, bool) or not isinstance(minimum, int) or minimum < 0:
                continue
            if stay_nights is not None and minimum > stay_nights:
                continue
            offers.append(normalized)
        return {"success": True, "count": len(offers), "packages": offers}
    except (ValueError, PmsError) as exc:
        return {"success": False, "error": str(exc), "packages": []}


async def select_hotel_package(
    hotel_id: int,
    package_id: int,
    pms: PmsClient | None = None,
) -> dict[str, Any]:
    try:
        validate_positive_int(hotel_id, "hotel_id")
        validate_positive_int(package_id, "package_id")
        rows = await fetch_hotel_packages(hotel_id, pms=pms)
        match = next(
            (
                row for row in rows
                if _package_id(row) == package_id
                and row.get("finAct") is not True
                and row.get("isActive") is not False
                and row.get("hotelId", row.get("hotelID", hotel_id)) == hotel_id
            ),
            None,
        )
        if match is None:
            return {"success": False, "selected": None, "error": "Package is not available for this hotel."}
        return {
            "success": True,
            "selected": _normalize_package(match),
            "confirmed_in_booking": False,
        }
    except (ValueError, PmsError) as exc:
        return {"success": False, "selected": None, "error": str(exc)}


async def remove_hotel_package(package_id: int) -> dict[str, Any]:
    try:
        validate_positive_int(package_id, "package_id")
        return {
            "success": True,
            "removed_package_id": package_id,
            "removed": True,
            "confirmed_in_booking": False,
        }
    except ValueError as exc:
        return {"success": False, "removed": None, "error": str(exc)}


def build_tools(ctx: SessionContext) -> list[ToolDefinition]:
    async def load_hotel_packages(
        stay_nights: int | None = None,
        package_type: str | None = None,
    ) -> dict[str, Any]:
        result = await offer_hotel_packages(
            ctx.hotel_id,
            stay_nights=stay_nights,
            package_type=package_type,
            pms=ctx.pms,
        )
        if not result["success"]:
            return error_envelope("packages_unavailable", result["error"], kind="transient")
        return success_envelope(result)

    async def validate_and_record_packages(
        package_choices: list[str],
        stay_nights: int | None = None,
        package_type: str | None = None,
    ) -> dict[str, Any]:
        if not isinstance(package_choices, list) or any(
            not isinstance(choice, str) or not choice.strip()
            for choice in package_choices
        ):
            return error_envelope("invalid_package_choices", "Package choices must be non-empty strings.", kind="validation")
        available = await offer_hotel_packages(
            ctx.hotel_id,
            stay_nights=stay_nights,
            package_type=package_type,
            pms=ctx.pms,
        )
        if not available["success"]:
            return error_envelope("packages_unavailable", available["error"], kind="transient")
        by_name_or_code = {}
        for package in available["packages"]:
            for value in (package["name"], package["code"]):
                if isinstance(value, str) and value.strip():
                    by_name_or_code[value.casefold()] = package
        unrecognized = [
            choice for choice in package_choices
            if choice.strip().casefold() not in by_name_or_code
        ]
        if unrecognized:
            return success_envelope({
                "recorded": False,
                "unrecognized": unrecognized,
                "package_choices": package_choices,
            })
        selected = []
        seen_ids = set()
        for choice in package_choices:
            package = by_name_or_code[choice.strip().casefold()]
            if package["package_id"] not in seen_ids:
                selected.append(package)
                seen_ids.add(package["package_id"])
        return success_envelope(
            {"recorded": True, "declined": not selected, "packages": selected},
            state_writes={"selected_package_ids": [item["package_id"] for item in selected]},
        )

    async def select_package(package_id: int) -> dict[str, Any]:
        result = await select_hotel_package(ctx.hotel_id, package_id, pms=ctx.pms)
        if not result["success"]:
            return error_envelope("package_not_available", result["error"], kind="validation")
        return success_envelope(result, state_writes={"selected_package_ids": [package_id]})

    async def remove_package(package_id: int) -> dict[str, Any]:
        result = remove_hotel_package(package_id)
        if not result["success"]:
            return error_envelope("invalid_package_id", result["error"], kind="validation")
        return success_envelope(result, state_writes={"selected_package_ids": []})

    return [
        ToolDefinition(
            name="load_hotel_packages",
            description="Lists active packages for this hotel and stay. Inputs: stay_nights (optional positive integer), package_type (optional string). Output: verified package names, descriptions, prices, and currencies.",
            fn=load_hotel_packages,
        ),
        ToolDefinition(
            name="validate_and_record_packages",
            description="Validates guest package picks or a decline against the current offered list. Inputs: package_choices (list of exact names/codes; empty list means decline), stay_nights, package_type. Output: confirmed selection/decline or unrecognized choices.",
            fn=validate_and_record_packages,
        ),
        ToolDefinition(
            name="select_package",
            description="Validates and records one package selection against this hotel's active packages. Inputs: package_id (positive integer). Output: validated selection.",
            fn=select_package,
        ),
        ToolDefinition(
            name="remove_package",
            description="Removes an unconfirmed package selection. Inputs: package_id (positive integer). Output: removal status.",
            fn=remove_package,
        ),
    ]

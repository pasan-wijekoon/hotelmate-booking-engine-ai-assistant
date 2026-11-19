from typing import Any

import httpx

from backend.config import PMS_ACCESS_TOKEN, PMS_API_BASE_URL


class PMSPackageError(RuntimeError):
    pass


async def fetch_hotel_packages(
    hotel_id: int,
    package_type: str | None = None,
) -> list[dict[str, Any]]:
    """Fetch active packages for one hotel from the PMS package API."""
    if hotel_id <= 0:
        raise ValueError("hotel_id must be positive.")
    if not PMS_API_BASE_URL:
        raise PMSPackageError("HotelMate PMS base URL is not configured.")
    if not PMS_ACCESS_TOKEN:
        raise PMSPackageError("HotelMate PMS access token is not configured.")

    params: dict[str, int | str] = {"hotelId": hotel_id}
    if package_type:
        params["packageType"] = package_type

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.get(
                f"{PMS_API_BASE_URL}/api/package",
                params=params,
                headers={
                    "Accept": "application/json",
                    "Authorization": f"Bearer {PMS_ACCESS_TOKEN}",
                },
            )
    except httpx.RequestError as exc:
        raise PMSPackageError("Unable to connect to the HotelMate PMS.") from exc

    if not response.is_success:
        raise PMSPackageError(
            f"HotelMate PMS package lookup failed with HTTP {response.status_code}."
        )

    try:
        payload = response.json()
    except ValueError as exc:
        raise PMSPackageError("HotelMate PMS returned invalid package JSON.") from exc
    if not isinstance(payload, list):
        raise PMSPackageError("HotelMate PMS returned an invalid package list.")

    packages: list[dict[str, Any]] = []
    for item in payload:
        if not isinstance(item, dict):
            raise PMSPackageError("HotelMate PMS returned a malformed package.")
        if item.get("hotelId") not in (None, hotel_id):
            continue
        if item.get("finAct") is False:
            continue
        if not isinstance(item.get("packageID"), int):
            raise PMSPackageError("HotelMate PMS returned a package without a valid package ID.")
        packages.append(item)
    return packages


def _public_package(package: dict[str, Any]) -> dict[str, Any]:
    return {
        "package_id": package["packageID"],
        "name": package.get("packageCode") or package.get("description") or "Package",
        "package_type": package.get("packageType"),
        "description": package.get("description"),
        "duration": package.get("duration"),
        "price": package.get("price"),
        "currency_code": package.get("currencyCode"),
        "min_stay": package.get("minStay"),
    }


async def offer_hotel_packages(
    hotel_id: int,
    stay_nights: int | None = None,
    package_type: str | None = None,
) -> dict[str, Any]:
    """Offer PMS packages that fit the hotel stay."""
    try:
        packages = await fetch_hotel_packages(hotel_id, package_type)
    except (PMSPackageError, ValueError) as exc:
        return {"success": False, "error": str(exc), "packages": []}

    eligible: list[dict[str, Any]] = []
    for package in packages:
        min_stay = package.get("minStay")
        if stay_nights is not None and isinstance(min_stay, int):
            if stay_nights < min_stay:
                continue
        eligible.append(_public_package(package))

    return {"success": True, "packages": eligible, "count": len(eligible)}


async def select_hotel_package(
    hotel_id: int,
    package_id: int,
) -> dict[str, Any]:
    """Validate a PMS package before the Booking agent adds it to a summary."""
    try:
        packages = await fetch_hotel_packages(hotel_id)
    except (PMSPackageError, ValueError) as exc:
        return {"success": False, "error": str(exc), "selected": None}

    package = next(
        (item for item in packages if item["packageID"] == package_id),
        None,
    )
    if package is None:
        return {
            "success": False,
            "error": "The package is not available for this hotel.",
            "selected": None,
        }

    return {
        "success": True,
        "selected": _public_package(package),
        "confirmed_in_booking": False,
    }


async def remove_hotel_package(package_id: int) -> dict[str, Any]:
    """Remove a package selection before the booking is confirmed."""
    if package_id <= 0:
        return {"success": False, "error": "package_id must be positive."}
    return {
        "success": True,
        "removed_package_id": package_id,
        "confirmed_in_booking": False,
    }


from backend.tools.default_agent_tools.common import (
    SessionContext,
    ToolDefinition,
    error_envelope,
    success_envelope,
    validate_positive_int,
)


def build_tools(ctx: SessionContext) -> list[ToolDefinition]:
    """Build context-bound upselling tools."""
    hotel_id = ctx.hotel_id

    async def offer_packages(stay_nights: int | None = None) -> dict[str, Any]:
        """Offer packages for the current stay."""
        res = await offer_hotel_packages(hotel_id=hotel_id, stay_nights=stay_nights)
        if res.get("success"):
            return success_envelope(data=res)
        return error_envelope("packages_error", res.get("error", "Error"), meta=res)

    async def select_package(package_id: int) -> dict[str, Any]:
        """Validate and select a package."""
        res = await select_hotel_package(hotel_id=hotel_id, package_id=package_id)
        if res.get("success"):
            return success_envelope(data=res)
        return error_envelope("select_package_error", res.get("error", "Error"), meta=res)

    async def remove_package(package_id: int) -> dict[str, Any]:
        """Remove a selected package."""
        res = await remove_hotel_package(package_id=package_id)
        if res.get("success"):
            return success_envelope(data=res)
        return error_envelope("remove_package_error", res.get("error", "Error"), meta=res)

    return [
        ToolDefinition(
            name="offer_packages",
            description=(
                "Lists available extra packages (spa, tours, airport pickup) for the hotel. "
                "Inputs: stay_nights (optional int). "
                "Output: packages list with package_id, description, price, and currency."
            ),
            fn=offer_packages,
        ),
        ToolDefinition(
            name="select_package",
            description=(
                "Validates and selects a package to add to the booking. "
                "Inputs: package_id (int). "
                "Output: selected package details."
            ),
            fn=select_package,
        ),
        ToolDefinition(
            name="remove_package",
            description=(
                "Removes a chosen package from the booking. "
                "Inputs: package_id (int). "
                "Output: confirmation of removal."
            ),
            fn=remove_package,
        ),
    ]
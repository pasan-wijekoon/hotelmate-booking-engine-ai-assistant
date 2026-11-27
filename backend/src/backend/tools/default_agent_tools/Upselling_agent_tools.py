"""
Upselling tools bound to SessionContext.
All PMS calls are made through ctx.pms (PmsClient) for consistent auth and testability.
Endpoint used:
  GET /api/package?hotelId=...&packageType=... — hotel package catalogue
"""

from typing import Any

from backend.tools.default_agent_tools.common import (
    SessionContext,
    ToolDefinition,
    error_envelope,
    success_envelope,
    validate_positive_int,
)


def _public_package(package: dict[str, Any]) -> dict[str, Any]:
    """Map a PMS package record to a guest-safe public dict."""
    p_id = package.get("packageID") or package.get("packageId")
    return {
        "package_id": p_id,
        "code": package.get("packageCode") or f"PKG_{p_id}",
        "name": package.get("description") or package.get("packageCode") or "Package",
        "package_type": package.get("packageType"),
        "description": package.get("description"),
        "duration": package.get("duration"),
        "price": package.get("price"),
        "currency_code": package.get("currencyCode"),
        "min_stay": package.get("minStay"),
    }


def build_tools(ctx: SessionContext) -> list[ToolDefinition]:
    """Build context-bound upselling tools."""
    hotel_id = ctx.hotel_id
    pms = ctx.pms

    async def _get_hotel_packages(package_type: str | None = None) -> list[dict[str, Any]]:
        """Fetch and filter active packages for the hotel from GET /api/package."""
        packages = await pms.get_packages(hotel_id=hotel_id, package_type=package_type)
        return [
            p for p in (packages or [])
            if isinstance(p, dict)
            and (p.get("hotelId") in (None, hotel_id))
            and p.get("finAct") is not True  # FinAct=true means deactivated in HotelMate
            and isinstance(p.get("packageID") or p.get("packageId"), int)
        ]

    async def load_hotel_packages(package_type: str | None = None) -> dict[str, Any]:
        """Load active packages for the hotel strictly via GET /api/package."""
        try:
            packages = await _get_hotel_packages(package_type)
        except Exception as exc:
            return error_envelope("load_packages_error", str(exc), kind="transient", retryable=True)

        return success_envelope(data={
            "packages": [_public_package(p) for p in packages],
            "count": len(packages),
        })

    async def offer_packages(stay_nights: int | None = None) -> dict[str, Any]:
        """List packages filtered by minimum stay nights."""
        try:
            packages = await _get_hotel_packages()
        except Exception as exc:
            return error_envelope("packages_error", str(exc), kind="transient", retryable=True)

        eligible = []
        for p in packages:
            min_stay = p.get("minStay")
            if stay_nights is not None and isinstance(min_stay, int) and stay_nights < min_stay:
                continue
            eligible.append(_public_package(p))

        return success_envelope(data={"packages": eligible, "count": len(eligible)})

    async def select_package(package_id: int) -> dict[str, Any]:
        """Validate and select a package to add to the booking."""
        try:
            validate_positive_int(package_id, "package_id")
            packages = await _get_hotel_packages()
        except Exception as exc:
            return error_envelope("select_package_error", str(exc), kind="transient", retryable=True)

        package = next(
            (p for p in packages if (p.get("packageID") or p.get("packageId")) == package_id),
            None,
        )
        if package is None:
            return error_envelope(
                "package_not_found",
                "The package is not available for this hotel.",
                kind="business_rule",
                retryable=False,
            )

        return success_envelope(
            data={"selected": _public_package(package), "confirmed_in_booking": False},
            state_writes={"selected_package_ids": [package_id]},
        )

    async def remove_package(package_id: int) -> dict[str, Any]:
        """Remove a selected package from the booking."""
        try:
            validate_positive_int(package_id, "package_id")
        except ValueError as exc:
            return error_envelope("validation_error", str(exc), kind="validation", retryable=False)

        return success_envelope(
            data={"removed_package_id": package_id, "confirmed_in_booking": False},
            state_writes={"selected_package_ids": []},
        )

    async def validate_and_record_packages(selections: list[str]) -> dict[str, Any]:
        """Validate package picks by name or code and record selected_package_ids to session."""
        try:
            packages = await _get_hotel_packages()
        except Exception as exc:
            return error_envelope("load_packages_error", str(exc), kind="transient", retryable=True)

        if not selections:
            return success_envelope(
                data={"selected_package_ids": [], "declined": True, "count": 0},
                state_writes={"selected_package_ids": []},
            )

        matched_ids: list[int] = []
        unrecognized: list[str] = []

        for item in selections:
            item_str = str(item).strip().casefold()
            match = next(
                (
                    p for p in packages
                    if str(p.get("packageID") or "").casefold() == item_str
                    or str(p.get("packageCode") or "").casefold() == item_str
                    or str(p.get("description") or "").casefold() == item_str
                    or item_str in str(p.get("description") or "").casefold()
                ),
                None,
            )
            if match:
                p_id = match.get("packageID") or match.get("packageId")
                if p_id and p_id not in matched_ids:
                    matched_ids.append(p_id)
            else:
                unrecognized.append(item)

        if unrecognized:
            return success_envelope(data={
                "valid": False,
                "unrecognized": unrecognized,
                "matched_ids": matched_ids,
                "message": (
                    f"Package(s) not recognised: {', '.join(unrecognized)}. "
                    "Please pick by exact name or code from the offered list."
                ),
            })

        return success_envelope(
            data={"valid": True, "selected_package_ids": matched_ids, "count": len(matched_ids)},
            state_writes={"selected_package_ids": matched_ids},
        )

    return [
        ToolDefinition(
            name="load_hotel_packages",
            description=(
                "Loads active packages for the hotel from GET /api/package. "
                "Inputs: package_type (optional str to filter by type). "
                "Output: packages list with package_id, code, name, description, price, and currency."
            ),
            fn=load_hotel_packages,
        ),
        ToolDefinition(
            name="offer_packages",
            description=(
                "Lists available extra packages (spa, tours, airport pickup, etc.) filtered by minimum stay. "
                "Inputs: stay_nights (optional int — number of nights in the stay). "
                "Output: packages list with package_id, name, description, price, and currency."
            ),
            fn=offer_packages,
        ),
        ToolDefinition(
            name="select_package",
            description=(
                "Validates and selects a package to add to the booking. "
                "Inputs: package_id (int). "
                "Output: selected package details and confirmed_in_booking=False."
            ),
            fn=select_package,
        ),
        ToolDefinition(
            name="remove_package",
            description=(
                "Removes a selected package from the booking. "
                "Inputs: package_id (int). "
                "Output: removed_package_id and confirmation of removal."
            ),
            fn=remove_package,
        ),
        ToolDefinition(
            name="validate_and_record_packages",
            description=(
                "Validates package picks by name or code and records selected_package_ids to session. "
                "Pass an empty list [] to record that the guest declined all packages. "
                "Inputs: selections (list of str — package names or codes). "
                "Output: valid bool, selected_package_ids list, and unrecognized list if any picks failed."
            ),
            fn=validate_and_record_packages,
        ),
    ]
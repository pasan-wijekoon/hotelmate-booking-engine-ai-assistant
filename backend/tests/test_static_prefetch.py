"""Tests for session-only static prefetch and live-only guarantees (D-32, D-44)."""

import httpx
import pytest

from backend.authentication import PmsAuthenticator
from backend.core.context import session_context
from backend.gateway import ActionGate, EgressPolicy, OutboundGateway
from backend.helpers import (
    PmsHelperClient,
    get_hotel_profile,
    get_meal_plans_and_countries,
    get_rate_plans,
    get_room_availability,
    get_room_types_and_images,
)
from tests.test_action_gate import Store


async def _public_dns(_host: str, _port: int) -> list[str]:
    return ["93.184.216.34"]


@pytest.mark.asyncio
async def test_prefetch_static_caches_per_session_only_and_never_caches_live_data() -> None:
    calls: dict[str, int] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        calls[path] = calls.get(path, 0) + 1
        if path.startswith("/api/ibe/hotels/by-guid/"):
            return httpx.Response(200, json={"hotelID": 1, "hotelGUID": "g-1", "hotelName": "H1"})
        if path.startswith("/api/hotelroomtype/hotel/guid/"):
            return httpx.Response(200, json=[{"hotelRoomTypeID": 10, "roomType": "Deluxe"}])
        if path.startswith("/api/hotelroomtypeimage/hotel/"):
            return httpx.Response(
                200,
                json=[{"hotelRoomTypeImageID": 1, "hotelRoomTypeID": 10, "imageURL": "https://img/1.jpg"}],
            )
        if path == "/api/mealplan":
            return httpx.Response(200, json=[{"mealPlanID": 1, "mealPlan": "BB", "shortCode": "BB"}])
        if path == "/api/country/countries-active-for-sale":
            return httpx.Response(
                200,
                json=[{"countryId": 1, "country": "Sri Lanka", "dialCode": "+94", "flagCode": "LK"}],
            )
        if path == "/api/ibe/room-type-availability":
            return httpx.Response(
                200,
                json=[{"roomTypeId": 10, "date": "2026-12-20", "noOfRooms": 5, "sold": 1}],
            )
        if path.startswith("/api/hotelrateplans/hotel/guid/"):
            return httpx.Response(
                200,
                json=[{"hotelRatePlanID": 1, "title": "BB", "roomTypeID": 10, "mealPlanID": 1, "rateCodeID": 1}],
            )
        return httpx.Response(404)

    gateway = OutboundGateway(
        EgressPolicy(["https://pms.example"]),
        resolver=_public_dns,
        transport=httpx.MockTransport(handler),
    )
    auth = PmsAuthenticator(gateway, "https://pms.example", "svc", "secret")
    auth._token = "tok"
    client = PmsHelperClient(auth, ActionGate(Store()), "https://pms.example")

    with session_context(1, "s1", "t1", hotel_guid="g-1"):
        prefetched = await client.prefetch_static("backend")
        assert prefetched["profile"].name == "H1"
        assert len(prefetched["room_types"]) == 1
        assert len(prefetched["meal_plans"]) == 1
        assert len(prefetched["countries"]) == 1

        # Second reads in same session hit cache (0 new HTTP calls).
        p2 = await get_hotel_profile(client, "backend")
        rt2 = await get_room_types_and_images(client, "backend")
        mc2 = await get_meal_plans_and_countries(client, "backend")
        assert p2.source.startswith("cache:session:")
        assert rt2.source.startswith("cache:session:")
        assert mc2.source.startswith("cache:")

        # Availability and rate plans are NEVER cached (D-32).
        await get_room_availability(client, "backend")
        await get_room_availability(client, "backend")
        await get_rate_plans(client, "backend")
        await get_rate_plans(client, "backend")

    assert calls["/api/ibe/hotels/by-guid/g-1"] == 1
    assert calls["/api/hotelroomtype/hotel/guid/g-1"] == 1
    assert calls["/api/mealplan"] == 1
    assert calls["/api/ibe/room-type-availability"] == 2
    assert calls["/api/hotelrateplans/hotel/guid/g-1"] == 2

    # Different session must NOT reuse s1's session static cache.
    with session_context(1, "s2", "t2", hotel_guid="g-1"):
        p_s2 = await get_hotel_profile(client, "backend")
        assert not p_s2.source.startswith("cache:")
    assert calls["/api/ibe/hotels/by-guid/g-1"] == 2

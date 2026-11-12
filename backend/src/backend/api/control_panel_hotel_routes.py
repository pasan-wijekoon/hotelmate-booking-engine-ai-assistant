import httpx
from fastapi import APIRouter, Header, HTTPException

from backend.config import PMS_API_BASE_URL

router = APIRouter(prefix="/api/control-panel/hotels", tags=["Control Panel Hotels"])


async def fetch_logged_user_hotels(
    authorization: str | None,
) -> list[dict[str, object]]:
    scheme, separator, token = (authorization or "").partition(" ")
    if not separator or scheme.lower() != "bearer" or not token.strip():
        raise HTTPException(status_code=401, detail="A valid bearer token is required.")

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.get(
                f"{PMS_API_BASE_URL}/api/hotel/logged-user-hotels",
                headers={"Accept": "application/json", "Authorization": authorization},
            )
    except httpx.RequestError as exc:
        raise HTTPException(
            status_code=502,
            detail="Unable to connect to the HotelMate PMS.",
        ) from exc

    if response.status_code in (401, 403):
        raise HTTPException(status_code=response.status_code, detail="The PMS rejected this session.")
    if not response.is_success:
        raise HTTPException(status_code=502, detail="HotelMate PMS hotel lookup failed.")

    try:
        hotels = response.json()
    except ValueError as exc:
        raise HTTPException(
            status_code=502,
            detail="HotelMate PMS returned an invalid hotel list.",
        ) from exc

    if not isinstance(hotels, list) or any(not isinstance(hotel, dict) for hotel in hotels):
        raise HTTPException(status_code=502, detail="HotelMate PMS returned an invalid hotel list.")

    return hotels


@router.get("/logged-user")
async def get_logged_user_hotels(
    authorization: str | None = Header(default=None),
) -> list[dict[str, object]]:
    return await fetch_logged_user_hotels(authorization)

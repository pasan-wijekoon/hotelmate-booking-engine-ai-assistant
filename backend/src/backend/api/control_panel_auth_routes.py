import httpx
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, ValidationError

from backend.config import PMS_API_BASE_URL

router = APIRouter(prefix="/api/control-panel/auth", tags=["Control Panel Authentication"])


class LoginRequest(BaseModel):
    user_name: str = Field(alias="userName", min_length=1)
    password: str = Field(min_length=1)


class AuthenticationResponse(BaseModel):
    accessToken: str
    refreshToken: str


@router.post("/login", response_model=AuthenticationResponse)
async def login(payload: LoginRequest) -> AuthenticationResponse:
    endpoint = f"{PMS_API_BASE_URL}/api/auth/login"

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.post(
                endpoint,
                json=payload.model_dump(by_alias=True),
                headers={"Accept": "application/json"},
            )
    except httpx.RequestError as exc:
        raise HTTPException(
            status_code=502,
            detail="Unable to connect to the HotelMate PMS.",
        ) from exc

    if response.status_code == 401:
        raise HTTPException(status_code=401, detail="Invalid username or password.")
    if response.status_code in (400, 422):
        raise HTTPException(status_code=400, detail="The PMS rejected the login request.")
    if not response.is_success:
        raise HTTPException(status_code=502, detail="HotelMate PMS login failed.")

    try:
        return AuthenticationResponse.model_validate(response.json())
    except (ValueError, ValidationError) as exc:
        raise HTTPException(
            status_code=502,
            detail="HotelMate PMS returned an invalid login response.",
        ) from exc

from fastapi import APIRouter

from backend.core.config import get_settings

router = APIRouter(prefix="/internal", tags=["internal"])


@router.get("/health")
async def health() -> dict:
    get_settings()
    return {"status": "ready"}

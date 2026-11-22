"""
Health check endpoints for monitoring system status.
"""

from fastapi import APIRouter
from backend.coordinator.llm import validate_llm_connectivity
from backend.config import NVIDIA_MODEL

router = APIRouter(prefix="/api/health", tags=["Health"])


@router.get("/llm")
async def health_check_llm():
    """
    Check LLM connectivity and configuration status.
    Useful for debugging chat issues.
    """
    status = await validate_llm_connectivity()
    
    # Add configuration hints
    config_info = {
        "mode": "cloud",
        "model": NVIDIA_MODEL,
    }
    
    if not status["healthy"]:
        hints = []
        hints.append("Check NVIDIA_API_KEY in backend/.env file")
        hints.append("Verify API key at: https://build.nvidia.com/")
        hints.append("Check your internet connection")
        
        status["troubleshooting_hints"] = hints
    
    return {
        **status,
        "configuration": config_info,
    }

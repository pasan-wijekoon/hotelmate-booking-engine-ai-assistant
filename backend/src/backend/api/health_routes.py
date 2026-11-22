"""
Health check endpoints for monitoring system status.
"""

from fastapi import APIRouter
from backend.coordinator.llm import validate_llm_connectivity
from backend.config import LLM_CLOUD, LLM_LOCAL, NVIDIA_MODEL, OLLAMA_CHAT_MODEL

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
        "mode": "cloud" if LLM_CLOUD else "local",
        "model": NVIDIA_MODEL if LLM_CLOUD else OLLAMA_CHAT_MODEL,
    }
    
    if not status["healthy"]:
        hints = []
        if LLM_CLOUD:
            hints.append("Check NVIDIA_API_KEY in backend/.env file")
            hints.append("Verify API key at: https://build.nvidia.com/")
            hints.append("Check your internet connection")
        else:
            hints.append("Ensure Ollama is running: ollama serve")
            hints.append(f"Verify model is available: ollama list")
            hints.append(f"Pull the model if needed: ollama pull {OLLAMA_CHAT_MODEL}")
        
        status["troubleshooting_hints"] = hints
    
    return {
        **status,
        "configuration": config_info,
    }

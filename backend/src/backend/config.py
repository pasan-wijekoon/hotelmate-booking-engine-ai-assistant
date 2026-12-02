import os
from pathlib import Path
from dotenv import load_dotenv

# Base directory for backend
BASE_DIR = Path(__file__).resolve().parent.parent.parent
load_dotenv(dotenv_path=BASE_DIR / ".env")


def _resolve_configured_path(raw_value: str | None, default: Path) -> Path:
    """Resolve a configured path; relative values are anchored at the backend root."""
    value = (raw_value or "").strip()
    if not value:
        return default
    path = Path(value).expanduser()
    return path if path.is_absolute() else BASE_DIR / path


HOST: str = os.getenv("HOST", "127.0.0.1")
PORT: int = int(os.getenv("PORT", "8000"))

PMS_API_BASE_URL: str = (os.getenv("HotelMate_PMS_BASE_URL") or "").rstrip("/")
PMS_ACCESS_TOKEN: str = (os.getenv("HotelMate_PMS_ACCESS_TOKEN") or "").strip()

# Public backend origin used in transcript links. Keep independent of the
# local bind settings so emailed links use the guest-facing address.
PUBLIC_SERVER_URL: str = os.getenv("PUBLIC_SERVER_URL", "http://localhost:5000").strip().rstrip("/")
PAYMENT_RETURN_URL: str = os.getenv(
    "PAYMENT_RETURN_URL",
    "https://hotelmate.app/payment/return",
).strip()
raw_origins = os.getenv("ALLOWED_ORIGINS", "http://localhost:5173,http://localhost:3000,http://127.0.0.1:5173")
ALLOWED_ORIGINS: list[str] = [origin.strip() for origin in raw_origins.split(",") if origin.strip()]

HOTEL_NAME: str = os.getenv("HOTEL_NAME", "").strip()
HOTEL_TIMEZONE: str = os.getenv("HOTEL_TIMEZONE", "Asia/Colombo").strip()

# MongoDB Configuration
MONGODB_URL: str = os.getenv("MONGODB_URL", "mongodb://localhost:27017")
MONGODB_DB_NAME: str = os.getenv("MONGODB_DB_NAME", "hotelmate_IBE_Agentic_AI_chatbot")

DATA_DIR: Path = BASE_DIR / "data" / "transcripts"
DATA_DIR.mkdir(parents=True, exist_ok=True)


HOTEL_INFORMATION_UPLOAD_DIR: Path = _resolve_configured_path(
    os.getenv("HOTEL_INFORMATION_UPLOAD_DIR"),
    BASE_DIR / "data" / "hotel_information_uploads",
)

HOTEL_INFORMATION_VECTOR_DIR: Path = _resolve_configured_path(
    os.getenv("HOTEL_INFORMATION_VECTOR_DIR"),
    BASE_DIR / "data" / "hotel_information_vectors",
)

SPECIALIZED_AGENT_TOOLS_DIR: Path = Path(
    os.getenv("AGENT_TOOLS_DIR", str(BASE_DIR / "src" / "backend" / "tools" / "specialized_agents"))
)
OLLAMA_BASE_URL: str = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")
OLLAMA_EMBEDDING_MODEL: str = os.getenv("OLLAMA_EMBEDDING_MODEL", "nomic-embed-text").strip()

NVIDIA_API_KEY: str = os.getenv("NVIDIA_API_KEY", "").strip()
NVIDIA_MODEL: str = os.getenv("NVIDIA_MODEL", "mistralai/mistral-large-4-1t-a52b").strip()
NVIDIA_BASE_URL: str = os.getenv(
    "NVIDIA_BASE_URL",
    "https://integrate.api.nvidia.com/v1",
).rstrip("/")

LANGFUSE_ENABLED: bool = os.getenv("LANGFUSE_ENABLED", "false").strip().lower() in (
    "1", "true", "yes", "on"
)
LANGFUSE_PUBLIC_KEY: str = os.getenv("LANGFUSE_PUBLIC_KEY", "").strip()
LANGFUSE_SECRET_KEY: str = os.getenv("LANGFUSE_SECRET_KEY", "").strip()
LANGFUSE_BASE_URL: str = (
    os.getenv("LANGFUSE_BASE_URL") or os.getenv("LANGFUSE_HOST") or "https://cloud.langfuse.com"
).strip().rstrip("/")

# AI Runtime & Governance Settings
MAX_CHAT_PROCESSES: int = int(os.getenv("MAX_CHAT_PROCESSES", "50"))
CHAT_PROCESS_IDLE_TIMEOUT_SECONDS: int = int(os.getenv("CHAT_PROCESS_IDLE_TIMEOUT_SECONDS", "900"))  # 15 minutes
MAX_COORDINATOR_STEPS: int = int(os.getenv("MAX_COORDINATOR_STEPS", "10"))
MAX_DELEGATIONS_PER_RUN: int = int(os.getenv("MAX_DELEGATIONS_PER_RUN", "6"))
MAX_IDENTICAL_TOOL_CALLS: int = int(os.getenv("MAX_IDENTICAL_TOOL_CALLS", "2"))
RUN_TIMEOUT_SECONDS: float = float(os.getenv("RUN_TIMEOUT_SECONDS", "60.0"))
TOOL_TIMEOUT_SECONDS: float = float(os.getenv("TOOL_TIMEOUT_SECONDS", "20.0"))
WORKER_READY_TIMEOUT_SECONDS: float = float(os.getenv("WORKER_READY_TIMEOUT_SECONDS", "30.0"))
MAX_CHAT_HISTORY_MESSAGES: int = int(os.getenv("MAX_CHAT_HISTORY_MESSAGES", "20"))

# Two-level ReAct runtime
AGENT_LEVEL_REACT: bool = os.getenv("AGENT_LEVEL_REACT", "true").strip().lower() in ("1", "true", "yes", "on")
AGENT_MAX_STEPS: int = int(os.getenv("AGENT_MAX_STEPS", "8"))
AGENT_MAX_IDENTICAL_CALLS: int = int(os.getenv("AGENT_MAX_IDENTICAL_CALLS", "2"))
AGENT_TIMEOUT_SECONDS: float = float(os.getenv("AGENT_TIMEOUT_SECONDS", "20.0"))
AGENT_MODEL: str = os.getenv("AGENT_MODEL", "").strip()
MAX_HANDOFFS_PER_RUN: int = int(os.getenv("MAX_HANDOFFS_PER_RUN", "2"))
SPECIALIZED_AGENT_CACHE_TTL_SECONDS: float = float(os.getenv("SPECIALIZED_AGENT_CACHE_TTL_SECONDS", "30"))

# LLM Retry Configuration
LLM_MAX_RETRIES: int = int(os.getenv("LLM_MAX_RETRIES", "1"))
LLM_RETRY_DELAY: float = float(os.getenv("LLM_RETRY_DELAY", "1.0"))
LLM_CONNECT_TIMEOUT_SECONDS: float = float(os.getenv("LLM_CONNECT_TIMEOUT_SECONDS", "5.0"))
LLM_READ_TIMEOUT_SECONDS: float = float(os.getenv("LLM_READ_TIMEOUT_SECONDS", "45.0"))



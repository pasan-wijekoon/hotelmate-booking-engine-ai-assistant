import os
from pathlib import Path
from dotenv import load_dotenv

# Base directory for backend
BASE_DIR = Path(__file__).resolve().parent.parent.parent
load_dotenv(dotenv_path=BASE_DIR / ".env")

HOST: str = os.getenv("HOST", "127.0.0.1")
PORT: int = int(os.getenv("PORT", "8000"))

PMS_API_BASE_URL: str = (os.getenv("HotelMate_PMS_BASE_URL") or "").rstrip("/")
PMS_ACCESS_TOKEN: str = (os.getenv("HotelMate_PMS_ACCESS_TOKEN") or "").strip()

# Base public URL used for transcript attachments
PUBLIC_SERVER_URL: str = os.getenv("PUBLIC_SERVER_URL", f"http://{HOST}:{PORT}").rstrip("/")

raw_origins = os.getenv("ALLOWED_ORIGINS", "http://localhost:5173,http://localhost:3000,http://127.0.0.1:5173")
ALLOWED_ORIGINS: list[str] = [origin.strip() for origin in raw_origins.split(",") if origin.strip()]

HOTEL_NAME: str = os.getenv("HOTEL_NAME", "").strip()

# MongoDB Configuration
MONGODB_URL: str = os.getenv("MONGODB_URL", "mongodb://localhost:27017")
MONGODB_DB_NAME: str = os.getenv("MONGODB_DB_NAME", "hotelmate_IBE_Agentic_AI_chatbot")

DATA_DIR: Path = BASE_DIR / "data" / "transcripts"
DATA_DIR.mkdir(parents=True, exist_ok=True)


raw_upload_dir = os.getenv("HOTEL_INFORMATION_UPLOAD_DIR", "").strip()
HOTEL_INFORMATION_UPLOAD_DIR: Path = (
    Path(raw_upload_dir).expanduser()
   
)
if not HOTEL_INFORMATION_UPLOAD_DIR.is_absolute():
    HOTEL_INFORMATION_UPLOAD_DIR = BASE_DIR / HOTEL_INFORMATION_UPLOAD_DIR
HOTEL_INFORMATION_VECTOR_DIR: Path = Path(
    os.getenv("HOTEL_INFORMATION_VECTOR_DIR", str(BASE_DIR / "data" / "hotel_information_vectors"))
)
SPECIALIZED_AGENT_TOOLS_DIR: Path = Path(
    os.getenv("AGENT_TOOLS_DIR", str(BASE_DIR / "src" / "backend" / "tools" / "specialized_agents"))
)
OLLAMA_BASE_URL: str = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")
OLLAMA_EMBEDDING_MODEL: str = os.getenv("OLLAMA_EMBEDDING_MODEL", "nomic-embed-text").strip()

# Ollama chat generation
OLLAMA_CHAT_MODEL: str = os.getenv("OLLAMA_CHAT_MODEL", "mistral").strip()

# Select exactly one chat provider. Embeddings continue to use Ollama.
LLM_LOCAL: bool = os.getenv("LLM_LOCAL", "true").strip().lower() in {"1", "true", "yes", "on"}
LLM_CLOUD: bool = os.getenv("LLM_CLOUD", "false").strip().lower() in {"1", "true", "yes", "on"}
NVIDIA_API_KEY: str = os.getenv("NVIDIA_API_KEY", "").strip()
NVIDIA_MODEL: str = os.getenv("NVIDIA_MODEL", "mistralai/mistral-large-4-1t-a52b").strip()
NVIDIA_BASE_URL: str = os.getenv(
    "NVIDIA_BASE_URL",
    "https://integrate.api.nvidia.com/v1",
).rstrip("/")

if LLM_LOCAL == LLM_CLOUD:
    raise ValueError("Set exactly one of LLM_LOCAL=true or LLM_CLOUD=true.")
if LLM_CLOUD and not NVIDIA_API_KEY:
    raise ValueError("NVIDIA_API_KEY is required when LLM_CLOUD=true.")

# AI Runtime & Governance Settings
MAX_CHAT_PROCESSES: int = int(os.getenv("MAX_CHAT_PROCESSES", "50"))
CHAT_PROCESS_IDLE_TIMEOUT_SECONDS: int = int(os.getenv("CHAT_PROCESS_IDLE_TIMEOUT_SECONDS", "900"))  # 15 minutes
MAX_COORDINATOR_STEPS: int = int(os.getenv("MAX_COORDINATOR_STEPS", "10"))
MAX_DELEGATIONS_PER_RUN: int = int(os.getenv("MAX_DELEGATIONS_PER_RUN", "4"))
MAX_IDENTICAL_TOOL_CALLS: int = int(os.getenv("MAX_IDENTICAL_TOOL_CALLS", "2"))
RUN_TIMEOUT_SECONDS: float = float(os.getenv("RUN_TIMEOUT_SECONDS", "60.0"))

# LLM Retry Configuration
LLM_MAX_RETRIES: int = int(os.getenv("LLM_MAX_RETRIES", "2"))
LLM_RETRY_DELAY: float = float(os.getenv("LLM_RETRY_DELAY", "1.0"))



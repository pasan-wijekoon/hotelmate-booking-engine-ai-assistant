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


LEGACY_HOTEL_INFORMATION_UPLOAD_DIR: Path = BASE_DIR / "data" / "hotel_information_uploads"
raw_upload_dir = os.getenv("HOTEL_INFORMATION_UPLOAD_DIR", "").strip()
HOTEL_INFORMATION_UPLOAD_DIR: Path = (
    Path(raw_upload_dir).expanduser()
    if raw_upload_dir
    else LEGACY_HOTEL_INFORMATION_UPLOAD_DIR
)
if not HOTEL_INFORMATION_UPLOAD_DIR.is_absolute():
    HOTEL_INFORMATION_UPLOAD_DIR = BASE_DIR / HOTEL_INFORMATION_UPLOAD_DIR
HOTEL_INFORMATION_VECTOR_DIR: Path = Path(
    os.getenv("HOTEL_INFORMATION_VECTOR_DIR", str(BASE_DIR / "data" / "hotel_information_vectors"))
)
OLLAMA_BASE_URL: str = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")
OLLAMA_EMBEDDING_MODEL: str = os.getenv("OLLAMA_EMBEDDING_MODEL", "nomic-embed-text").strip()
OPENROUTER_API_KEY: str = os.getenv("OPENROUTER_API_KEY", "").strip()
OPENROUTER_MODEL: str = os.getenv(
    "OPENROUTER_MODEL", "google/gemma-4-26b-a4b-it"
).strip()

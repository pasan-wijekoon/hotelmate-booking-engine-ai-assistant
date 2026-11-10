import os
from pathlib import Path
from dotenv import load_dotenv

# Base directory for backend
BASE_DIR = Path(__file__).resolve().parent.parent.parent
load_dotenv(dotenv_path=BASE_DIR / ".env")

HOST: str = os.getenv("HOST", "127.0.0.1")
PORT: int = int(os.getenv("PORT", "8000"))

PMS_API_BASE_URL: str = os.getenv("PMS_API_BASE_URL", "https://api.hotelmate.app").rstrip("/")
PMS_ACCESS_TOKEN: str = os.getenv("PMS_ACCESS_TOKEN", "").strip()

# Base public URL used for transcript attachments
PUBLIC_SERVER_URL: str = os.getenv("PUBLIC_SERVER_URL", f"http://{HOST}:{PORT}").rstrip("/")

raw_origins = os.getenv("ALLOWED_ORIGINS", "http://localhost:5173,http://localhost:3000,http://127.0.0.1:5173")
ALLOWED_ORIGINS: list[str] = [origin.strip() for origin in raw_origins.split(",") if origin.strip()]

HOTEL_NAME: str = os.getenv("HOTEL_NAME", "").strip()

DATA_DIR: Path = BASE_DIR / "data" / "transcripts"
DATA_DIR.mkdir(parents=True, exist_ok=True)

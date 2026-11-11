import logging
import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.config import ALLOWED_ORIGINS, HOST, PORT
from backend.api.transcript_routes import router as transcript_router
from backend.api.control_panel_auth_routes import router as control_panel_auth_router
from backend.api.control_panel_hotel_routes import router as control_panel_hotel_router

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
)
logger = logging.getLogger(__name__)

app = FastAPI(
    title="HotelMate AI Assistant API",
    description="Backend API for HotelMate Booking Engine AI Assistant",
    version="1.0.0"
)

# CORS setup
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS or ["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include routers
app.include_router(transcript_router)
app.include_router(control_panel_auth_router)
app.include_router(control_panel_hotel_router)


def main() -> None:
    logger.info(f"Starting HotelMate AI Backend on {HOST}:{PORT}")
    uvicorn.run("backend.main:app", host=HOST, port=PORT, reload=True)

if __name__ == "__main__":
    main()

import logging
import sys
from contextlib import asynccontextmanager
import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.runtime import configure_asyncio_for_subprocesses, should_enable_reload
from backend.config import ALLOWED_ORIGINS, HOST, PORT
from backend.database.database import connect_to_mongo, close_mongo_connection, db_manager
from backend.api.transcript_routes import router as transcript_router
from backend.api.control_panel_auth_routes import router as control_panel_auth_router
from backend.api.hotel_information_routes import router as hotel_information_router
from backend.api.chat_session_routes import router as chat_session_router
from backend.api.chat_stream_routes import router as chat_stream_router
from backend.api.widget_config_routes import router as widget_config_router
from backend.api.agent_routes import router as agent_routes
from backend.api.health_routes import router as health_router
from backend.agents.default.coordinator.session_manager import default_session_manager
from backend.llm import validate_llm_connectivity
from backend.observability.langfuse import shutdown_langfuse

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
)
logger = logging.getLogger(__name__)

configure_asyncio_for_subprocesses()


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup: Connect to MongoDB and initialize indexes
    await connect_to_mongo()
    
    # Validate LLM connectivity (non-blocking)
    logger.info("Validating LLM configuration...")
    llm_status = await validate_llm_connectivity()
    if not llm_status["healthy"]:
        logger.warning(f"LLM validation failed: {llm_status['error']}")
        logger.warning("Chat functionality may be impaired. Please check configuration.")
    
    await default_session_manager.start_reaper()
    yield
    # Shutdown: Close database connection and cleanup chat processes
    await default_session_manager.stop_reaper()
    await close_mongo_connection()
    shutdown_langfuse()


app = FastAPI(
    title="HotelMate AI Assistant API",
    description="Backend API for HotelMate Booking Engine AI Assistant",
    version="1.0.0",
    lifespan=lifespan,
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
app.include_router(hotel_information_router)
app.include_router(chat_session_router)
app.include_router(chat_stream_router)
app.include_router(widget_config_router)
app.include_router(agent_routes)
app.include_router(health_router)


def main() -> None:
    logger.info(f"Starting HotelMate AI Backend on {HOST}:{PORT}")
    reload_enabled = should_enable_reload()
    if not reload_enabled:
        logger.info("Automatic reload is disabled on Windows to preserve subprocess support.")
    # Uvicorn's asyncio loop setup selects WindowsSelectorEventLoopPolicy on
    # Windows. That policy cannot create subprocesses, which the chat worker
    # manager requires. runtime.py has already selected Proactor, so leave the
    # policy intact on Windows and let asyncio use it.
    loop = "none" if sys.platform == "win32" else "auto"
    uvicorn.run("backend.main:app", host=HOST, port=PORT, reload=reload_enabled, loop=loop)

if __name__ == "__main__":
    main()

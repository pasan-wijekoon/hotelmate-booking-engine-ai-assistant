from contextlib import asynccontextmanager

from beanie import init_beanie
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from pymongo import AsyncMongoClient

from backend.api.router import api_router
from backend.authentication import build_pms_authenticator
from backend.core.config import get_settings
from backend.core.logging import configure_logging
from backend.data.models import (
    AiUsageDaily,
    ControlSession,
    CustomAssistant,
    CustomHelper,
    CustomVersion,
    Document,
    EmailOtp,
    GuestDataRequest,
    HelperSecret,
    Hotel,
    HotelDailyStats,
    HotelSettings,
    Inbox,
    Job,
    Lead,
    LeaderLease,
    Message,
    OrchestrationRecord,
    OrderReference,
    Outbox,
    PmsApiConfig,
    RateBucket,
    Rating,
    RunRecord,
    SafetySignal,
    Session,
    SessionLease,
    Transcript,
)
from backend.gateway import build_gateway


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    client = AsyncMongoClient(settings.mongo_uri)
    app.state.mongo_client = client
    app.state.database = client[settings.mongo_database]
    await init_beanie(
        database=app.state.database,
        document_models=[
            Session,
            Message,
            Inbox,
            Outbox,
            SessionLease,
            ControlSession,
            Hotel,
            RateBucket,
            Job,
            Transcript,
            Rating,
            EmailOtp,
            OrchestrationRecord,
            RunRecord,
            SafetySignal,
            Document,
            CustomAssistant,
            CustomHelper,
            CustomVersion,
            HelperSecret,
            PmsApiConfig,
            Lead,
            HotelSettings,
            HotelDailyStats,
            AiUsageDaily,
            GuestDataRequest,
            OrderReference,
            LeaderLease,
        ],
    )
    app.state.gateway = build_gateway(settings)
    app.state.pms_auth = build_pms_authenticator(app.state.gateway, settings)
    try:
        yield
    finally:
        await app.state.gateway.aclose()
        await client.close()


def create_app() -> FastAPI:
    configure_logging()
    settings = get_settings()
    app = FastAPI(
        title="HotelMate IBE AI Assistant", version="0.1.0", lifespan=lifespan
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(api_router)
    FastAPIInstrumentor.instrument_app(app)
    return app

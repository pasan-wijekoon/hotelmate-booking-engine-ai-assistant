from functools import lru_cache

from pydantic import AliasChoices, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", extra="ignore"
    )

    mongo_uri: str = Field(
        default="mongodb://127.0.0.1:27017",
        validation_alias=AliasChoices(
            "DATABASE_CONNECTION_URL", "MONGODB_URI", "HOTELMATE_MONGO_URI"
        ),
    )
    mongo_database: str = Field(
        default="HotelMate_IBE_AI_ASSISTANT",
        validation_alias=AliasChoices(
            "DATABASE_NAME", "MONGODB_DATABASE", "HOTELMATE_MONGO_DATABASE"
        ),
    )
    cors_origins: list[str] = Field(
        default_factory=lambda: ["http://127.0.0.1:5173", "http://localhost:5173"],
        validation_alias=AliasChoices(
            "ALLOWED_WEB_APP_ORIGINS", "CORS_ORIGINS", "HOTELMATE_CORS_ORIGINS"
        ),
    )
    control_jwt_secret: SecretStr = Field(
        default=SecretStr("development-only-control-secret-change-me"),
        validation_alias=AliasChoices(
            "CONTROL_PANEL_TOKEN_SECRET", "JWT_SECRET", "HOTELMATE_CONTROL_JWT_SECRET"
        ),
    )
    control_jwt_ttl_seconds: int = Field(
        default=3600,
        validation_alias=AliasChoices(
            "CONTROL_PANEL_TOKEN_LIFETIME_SECONDS",
            "JWT_TTL_SECONDS",
            "HOTELMATE_CONTROL_JWT_TTL_SECONDS",
        ),
    )
    fernet_key: str = Field(
        default="",
        validation_alias=AliasChoices(
            "PMS_CREDENTIAL_ENCRYPTION_KEY", "FERNET_KEY", "HOTELMATE_FERNET_KEY"
        ),
    )
    pms_login_url: str = Field(
        default="",
        validation_alias=AliasChoices(
            "PMS_SERVICE_URL", "PMS_LOGIN_URL", "HOTELMATE_PMS_LOGIN_URL"
        ),
    )
    pms_auth_username: str = Field(
        default="",
        validation_alias=AliasChoices(
            "PMS_AUTH_USERNAME", "PMS_USERNAME", "HOTELMATE_PMS_USERNAME"
        ),
    )
    pms_auth_password: SecretStr = Field(
        default=SecretStr(""),
        validation_alias=AliasChoices(
            "PMS_AUTH_PASSWORD", "PMS_PASSWORD", "HOTELMATE_PMS_PASSWORD"
        ),
    )
    # Extra https origins the outbound gateway may call. The origin of
    # PMS_SERVICE_URL is always allowed.
    egress_allowed_origins: list[str] = Field(
        default_factory=list,
        validation_alias=AliasChoices("EGRESS_ALLOWED_ORIGINS"),
    )
    # Development only: origins that may use http and private addresses.
    egress_private_origins: list[str] = Field(
        default_factory=list,
        validation_alias=AliasChoices("EGRESS_DEVELOPMENT_PRIVATE_ORIGINS"),
    )
    # AI-service origins: allow-listed, and only M and G components may call them.
    ai_service_origins: list[str] = Field(
        default_factory=list, validation_alias=AliasChoices("AI_SERVICE_ORIGINS")
    )
    egress_proxy_url: str = Field(
        default="", validation_alias=AliasChoices("EGRESS_PROXY_URL")
    )
    egress_rate_capacity: int = Field(
        default=20, ge=1, validation_alias=AliasChoices("EGRESS_RATE_CAPACITY")
    )
    egress_rate_per_second: float = Field(
        default=10.0, gt=0, validation_alias=AliasChoices("EGRESS_RATE_PER_SECOND")
    )
    server_host: str = Field(
        default="0.0.0.0",
        validation_alias=AliasChoices(
            "BACKEND_SERVER_HOST", "SERVER_HOST", "HOTELMATE_SERVER_HOST"
        ),
    )
    server_port: int = Field(
        default=8000,
        validation_alias=AliasChoices(
            "BACKEND_SERVER_PORT", "SERVER_PORT", "HOTELMATE_SERVER_PORT"
        ),
    )

    @property
    def pms_base_url(self) -> str:
        base = self.pms_login_url.rstrip("/")
        for suffix in ("/api/auth/login", "/auth/login", "/api"):
            if base.endswith(suffix):
                return base[: -len(suffix)]
        return base


@lru_cache
def get_settings() -> Settings:
    return Settings()

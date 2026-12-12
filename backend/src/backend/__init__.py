from backend.app import create_app


def main() -> None:
    import uvicorn

    from backend.core.config import get_settings

    settings = get_settings()
    uvicorn.run(
        "backend.app:create_app",
        factory=True,
        host=settings.server_host,
        port=settings.server_port,
    )


__all__ = ["create_app", "main"]

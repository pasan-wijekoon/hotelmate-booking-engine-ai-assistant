from backend.app import create_app


def test_app_health_and_openapi():
    app = create_app()
    schema = app.openapi()
    assert app.title == "HotelMate IBE AI Assistant"
    assert "/internal/health" in schema["paths"]
    assert "/widget/session" in schema["paths"]
    assert "/widget/messages" in schema["paths"]
    assert "/control/auth/login" in schema["paths"]

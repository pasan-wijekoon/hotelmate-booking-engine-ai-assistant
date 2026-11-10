import pytest
from fastapi.testclient import TestClient
from backend.main import app
from backend.service.transcript_service import mask_sensitive_info

client = TestClient(app)

def test_mask_sensitive_info():
    raw = "My card is 4111 2222 3333 4444 and cvv: 123"
    masked = mask_sensitive_info(raw)
    assert "4111" not in masked
    assert "4444" in masked
    assert "cvv: ***" in masked

def test_export_transcript():
    payload = {
        "email": "pasanhotelmate@gmail.com",
        "messages": [
            {"role": "user", "text": "Can I book a double room?", "t": 1731234000000},
            {"role": "assistant", "text": "Sure, a deluxe double room is available.", "t": 1731234005000}
        ],
        "session_title": "Test Booking Session",
        "hotel_name": "Sunset Resort"
    }
    response = client.post("/api/chat/export-transcript", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert "transcript_id" in data
    assert "/api/transcript/" in data["download_url"]
    assert "/api/transcript/" in data["view_url"]

    transcript_id = data["transcript_id"]

    # Verify viewing txt directly in browser
    view_resp = client.get(f"/api/transcript/{transcript_id}")
    assert view_resp.status_code == 200
    assert "text/plain" in view_resp.headers.get("content-type", "")
    assert "Sunset Resort - Chat Transcript" in view_resp.text
    assert "Can I book a double room?" in view_resp.text

    # Verify download text attachment
    down_resp = client.get(f"/api/transcript/{transcript_id}?download=true")
    assert down_resp.status_code == 200
    assert "Sunset Resort - Chat Transcript" in down_resp.text
    assert "Can I book a double room?" in down_resp.text

def test_email_transcript_endpoint():
    payload = {
        "email": "pasanhotelmate@gmail.com",
        "messages": [
            {"role": "user", "text": "Hello, do you accept late checkout?", "t": 1731234000000},
            {"role": "assistant", "text": "Yes, until 1:00 PM upon availability.", "t": 1731234005000}
        ],
        "session_title": "Late Checkout Inquiry",
        "hotel_name": "Sunset Resort"
    }
    response = client.post("/api/chat/email-transcript", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert "transcript_id" in data
    assert "email_result" in data
    assert data["email_result"]["success"] is True
    assert data["email_result"]["attachment_url"] == data["download_url"]

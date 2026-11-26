import pytest
from fastapi.testclient import TestClient
from backend.main import app
from backend.config import HOTEL_NAME
from backend.config import DATA_DIR
from backend.service.transcript_service import (
    MessageItem,
    mask_sensitive_info,
    save_chat_transcript,
)

client = TestClient(app)

def test_mask_sensitive_info():
    # Use a Luhn-valid Visa test card number: 4532015112830366
    raw = "My card is 4532 0151 1283 0366 and cvv: 123"
    masked = mask_sensitive_info(raw)
    assert "4532" not in masked
    assert "0366" in masked   # last 4 digits visible
    assert "cvv: ***" in masked

def test_saved_transcript_structure():
    # Use a Luhn-valid Visa test card: 4532015112830366
    payload = {
        "messages": [
            {"role": "user", "text": "Can I book a double room?", "t": 1731234000000},
            {"role": "assistant", "text": "Sure, a deluxe double room is available. Card: 4532 0151 1283 0366, CVV: 123.", "t": 1731234005000}
        ],
        "session_title": "Test Booking Session",
        "hotel_name": "Sunset Resort"
    }
    saved = save_chat_transcript(
        messages=[MessageItem(**message) for message in payload["messages"]],
        session_title=payload["session_title"],
        hotel_name=payload["hotel_name"],
    )

    # Verify viewing txt directly in browser
    view_resp = client.get(f"/api/transcript/{saved.transcript_id}")
    assert view_resp.status_code == 200
    assert "text/plain" in view_resp.headers.get("content-type", "")
    hotel_name = HOTEL_NAME or "Sunset Resort"
    assert f"{hotel_name} - Chat Transcript" in view_resp.text
    assert "Can I book a double room?" in view_resp.text
    assert "4532" not in view_resp.text  # Luhn-valid card masked
    assert "cvv: ***" in view_resp.text.lower()
    assert f"Thank you for contacting {hotel_name}." in view_resp.text

    # Verify download text attachment
    down_resp = client.get(f"/api/transcript/{saved.transcript_id}?download=true")
    assert down_resp.status_code == 200
    assert f"{hotel_name} - Chat Transcript" in down_resp.text


    assert "Can I book a double room?" in down_resp.text

    export_resp = client.post("/api/chat/export-transcript", json=payload)
    assert export_resp.status_code == 404

def test_hotel_transcript_is_saved_and_served_from_hotel_folder():
    hotel_id = 78231
    saved = save_chat_transcript(
        messages=[MessageItem(role="user", text="Hotel scoped transcript")],
        hotel_name="Sunset Resort",
        hotel_id=hotel_id,
    )

    assert (DATA_DIR / str(hotel_id) / f"{saved.transcript_id}.txt").exists()
    response = client.get(f"/api/transcript/{saved.transcript_id}")
    assert response.status_code == 200
    assert "Hotel scoped transcript" in response.text

def test_email_transcript_endpoint():
    # Use a Luhn-valid Visa test card: 4532015112830366
    transcript_text = (
        "========================================\n"
        "Sunset Resort - Chat Transcript\n"
        "Session: Late Checkout Inquiry\n"
        "Exported: 2026-11-11 00:00:00 UTC\n"
        "========================================\n\n"
        "[2024-11-10 15:40:00] Guest:\nHello, do you accept late checkout?\n\n"
        "[2024-11-10 15:40:05] Sunset Resort Assistant:\n"
        "Card: 4532 0151 1283 0366, CVV: 123.\n\n"
        "----------------------------------------\n"
        "Thank you for contacting Sunset Resort.\n"
        "For privacy or booking inquiries, please contact Sunset Resort support.\n"
        "----------------------------------------"
    )
    payload = {
        "email": "pasanhotelmate@gmail.com",
        "messages": [
            {"role": "user", "text": "Hello, do you accept late checkout?", "t": 1731234000000},
            {"role": "assistant", "text": "Yes, until 1:00 PM upon availability.", "t": 1731234005000}
        ],
        "session_title": "Late Checkout Inquiry",
        "hotel_name": "Sunset Resort",
        "hotel_id": 78232,
        "transcript_text": transcript_text
    }
    response = client.post("/api/chat/email-transcript", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert "transcript_id" in data
    assert "email_result" in data
    assert data["email_result"]["success"] is True
    assert data["email_result"]["attachment_url"] == data["download_url"]
    saved = client.get(f"/api/transcript/{data['transcript_id']}")
    assert saved.status_code == 200
    assert "4532" not in saved.text  # Luhn-valid card number masked
    assert "CVV: ***" in saved.text
    assert "[2024-11-10 15:40:00] Guest:" in saved.text
    assert "Sunset Resort - Chat Transcript" in saved.text
    assert (DATA_DIR / "78232" / f"{data['transcript_id']}.txt").exists()

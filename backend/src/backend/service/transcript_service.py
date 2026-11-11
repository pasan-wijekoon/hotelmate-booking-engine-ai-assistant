import re
import uuid
from datetime import datetime, timezone
from typing import List, Optional
from pydantic import BaseModel

from backend.config import DATA_DIR, PUBLIC_SERVER_URL, HOTEL_NAME

class MessageItem(BaseModel):
    role: str
    text: str
    t: Optional[int] = None

class TranscriptCreateRequest(BaseModel):
    email: str
    messages: List[MessageItem]
    session_title: Optional[str] = "HotelMate Chat"
    hotel_name: Optional[str] = "HotelMate"
    transcript_text: Optional[str] = None

class TranscriptResponse(BaseModel):
    transcript_id: str
    download_url: str
    view_url: str
    created_at: str

def mask_sensitive_info(text: str) -> str:
    """Mask payment card numbers, CVV, and sensitive credentials per FR-143."""
    # Mask card numbers (13-19 digits, possibly separated by spaces or dashes)
    card_pattern = r'\b(?:\d[ -]*?){13,19}\b'
    def replace_card(match):
        digits = re.sub(r'\D', '', match.group(0))
        if 13 <= len(digits) <= 19:
            return f"**** **** **** {digits[-4:]}"
        return match.group(0)
    
    masked = re.sub(card_pattern, replace_card, text)
    # Mask cvv/cvc patterns
    masked = re.sub(r'(?i)\b(cvv|cvc|security\s*code)[:=\s]+(\d{3,4})\b', r'\1: ***', masked)
    return masked

def format_timestamp(epoch_ms: Optional[int]) -> str:
    if epoch_ms:
        try:
            return datetime.fromtimestamp(epoch_ms / 1000.0).strftime("%Y-%m-%d %H:%M:%S")
        except Exception:
            pass
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")

def generate_plain_text(
    messages: List[MessageItem],
    session_title: str,
    hotel_name: Optional[str],
    created_at_str: str
) -> str:
    active_hotel = hotel_name or HOTEL_NAME or ""
    header_title = f"{active_hotel} - Chat Transcript" if active_hotel else "Chat Transcript"
    assistant_name = f"{active_hotel} Assistant" if active_hotel else "Assistant"

    lines = [
        "========================================",
        header_title,
        f"Session: {session_title}",
        f"Exported: {created_at_str}",
        "========================================\n"
    ]
    for msg in messages:
        sender = "Guest" if msg.role.lower() in ("user", "guest") else assistant_name
        time_str = format_timestamp(msg.t)
        cleaned_text = mask_sensitive_info(msg.text)
        lines.append(f"[{time_str}] {sender}:")
        lines.append(f"{cleaned_text}\n")
    
    lines.append("\n----------------------------------------")
    if active_hotel:
        lines.append(f"Thank you for contacting {active_hotel}.")
        lines.append(f"For privacy or booking inquiries, please contact {active_hotel} support.")
    else:
        lines.append("Thank you for reaching out.")
        lines.append("For privacy or booking inquiries, please contact support.")
    lines.append("----------------------------------------")
    return "\n".join(lines)

def save_chat_transcript(
    messages: List[MessageItem],
    session_title: Optional[str] = None,
    hotel_name: Optional[str] = None,
    transcript_text: Optional[str] = None
) -> TranscriptResponse:
    transcript_id = uuid.uuid4().hex
    created_at_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    if transcript_text is None:
        title = session_title or "HotelMate Chat"
        hotel = HOTEL_NAME or hotel_name or ""
        txt_content = generate_plain_text(messages, title, hotel, created_at_str)
    else:
        txt_content = mask_sensitive_info(transcript_text)
    txt_path = DATA_DIR / f"{transcript_id}.txt"
    with open(txt_path, "w", encoding="utf-8") as f:
        f.write(txt_content)

    return TranscriptResponse(
        transcript_id=transcript_id,
        download_url=f"{PUBLIC_SERVER_URL}/api/transcript/{transcript_id}?download=true",
        view_url=f"{PUBLIC_SERVER_URL}/api/transcript/{transcript_id}",
        created_at=created_at_str
    )

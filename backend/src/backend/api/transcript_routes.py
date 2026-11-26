from pathlib import Path
from fastapi import APIRouter, HTTPException, Query, Response
from fastapi.responses import HTMLResponse, FileResponse
from pydantic import BaseModel
from typing import List, Optional

from backend.config import DATA_DIR, HOTEL_NAME
from backend.service.transcript_service import (
    TranscriptCreateRequest,
    save_chat_transcript,
)
from backend.service.pms_email_service import send_pms_email

router = APIRouter(prefix="/api", tags=["Chat Transcript"])

class EmailTranscriptRequest(BaseModel):
    email: str
    messages: List[dict]
    session_title: Optional[str] = "HotelMate Chat"
    hotel_name: Optional[str] = "HotelMate"

class EmailTranscriptResponse(BaseModel):
    success: bool = True
    transcript_id: str
    view_url: str
    download_url: str
    email_result: dict

@router.post("/chat/email-transcript", response_model=EmailTranscriptResponse)
async def send_chat_transcript_email(payload: TranscriptCreateRequest):
    """
    Main orchestration endpoint:
    1. First formats and saves the chat transcript.
    2. Serves transcript via public URL.
    3. Calls the PMS email API (POST /api/email/send) with the transcript link.
    4. Returns status to the frontend.
    """
    if not payload.email or "@" not in payload.email:
        raise HTTPException(status_code=400, detail="Invalid email address.")
    if not payload.messages:
        raise HTTPException(status_code=400, detail="Cannot send an empty transcript.")
    if payload.transcript_text is not None and not payload.transcript_text.strip():
        raise HTTPException(status_code=400, detail="Transcript text cannot be empty.")

    # 1. Format and save transcript
    transcript_info = save_chat_transcript(
        messages=payload.messages,
        session_title=payload.session_title,
        hotel_name=payload.hotel_name,
        transcript_text=payload.transcript_text,
        hotel_id=payload.hotel_id
    )

    # 2. Call PMS Email API with attachment link
    hotel = HOTEL_NAME or "Support"
    subject = f"Your Chat Transcript - {HOTEL_NAME}" if HOTEL_NAME else "Your Chat Transcript"
    body = (
        "Hello,\n\n"
        f"Thank you for contacting {hotel}. Here is the transcript of your conversation:\n"
        f"{transcript_info.view_url}\n\n"
        "You can also download a copy directly:\n"
        f"{transcript_info.download_url}\n\n"
        f"Best regards,\n{hotel} Team"
    )

    email_res = await send_pms_email(
        to_email=payload.email,
        subject=subject,
        body=body,
        attachment_url=transcript_info.download_url,
        hotel_name=HOTEL_NAME
    )

    if not email_res.get("success", False):
        raise HTTPException(
            status_code=502,
            detail=f"Failed to deliver email through PMS service: {email_res.get('error', 'Unknown error')}"
        )

    return EmailTranscriptResponse(
        success=True,
        transcript_id=transcript_info.transcript_id,
        view_url=transcript_info.view_url,
        download_url=transcript_info.download_url,
        email_result=email_res
    )

@router.get("/transcript/{transcript_id}")
async def get_transcript_view(
    transcript_id: str,
    download: bool = Query(False, description="Whether to trigger download attachment of .txt file")
):
    """
    Serves the chat transcript as plain text (.txt).
    If ?download=true, triggers file download prompt.
    Otherwise displays the plain text transcript directly in the browser with UTF-8 encoding.
    """
    # Transcript IDs are UUID hex strings; search hotel directories for new
    # files while retaining root-level lookup for previously saved transcripts.
    if not transcript_id.isalnum() or len(transcript_id) != 32:
        raise HTTPException(status_code=404, detail="Transcript not found or expired.")
    txt_path = DATA_DIR / f"{transcript_id}.txt"
    if not txt_path.exists():
        txt_path = next(
            (candidate for candidate in DATA_DIR.glob(f"*/{transcript_id}.txt") if candidate.is_file()),
            txt_path,
        )

    if not txt_path.exists():
        raise HTTPException(status_code=404, detail="Transcript not found or expired.")

    if download:
        hotel_slug = (
            HOTEL_NAME.lower().replace(" ", "-").replace("/", "-")
            if HOTEL_NAME
            else "hotel"
        )
        safe_filename = f"{hotel_slug}-transcript-{transcript_id[:8]}.txt"
        return FileResponse(
            path=txt_path,
            filename=safe_filename,
            media_type="text/plain; charset=utf-8"
        )

    with open(txt_path, "r", encoding="utf-8") as f:
        txt_text = f.read()

    return Response(
        content=txt_text,
        media_type="text/plain; charset=utf-8",
        headers={"Content-Type": "text/plain; charset=utf-8"}
    )

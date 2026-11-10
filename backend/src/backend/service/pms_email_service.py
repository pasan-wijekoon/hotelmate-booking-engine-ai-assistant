import logging
import httpx
from typing import Dict, Any, Optional

from backend.config import PMS_API_BASE_URL, PMS_ACCESS_TOKEN

logger = logging.getLogger(__name__)

# Function to send email using PMS API
async def send_pms_email(
    to_email: str,
    subject: str,
    body: str,
    attachment_url: str,
    hotel_name: str = "HotelMate"
) -> Dict[str, Any]:
    """
    Sends an email to the guest using the PMS API endpoint POST /api/email/send.
    If no PMS_ACCESS_TOKEN is configured (local dev/mock mode), simulates successful transmission.
    """
    endpoint = f"{PMS_API_BASE_URL}/api/email/send"

    filename = f"{hotel_name}-chat-transcript.txt" if hotel_name else "chat-transcript.txt"
    payload = {
        "toEmail": to_email,
        "ToEmail": to_email,
        "to": to_email,
        "recipient": to_email,
        "subject": subject,
        "Subject": subject,
        "body": body,
        "Body": body,
        "html": f"<p>{body}</p><p><a href='{attachment_url}'>View or Download Chat Transcript</a></p>",
        "HtmlBody": f"<p>{body}</p><p><a href='{attachment_url}'>View or Download Chat Transcript</a></p>",
        "attachment_url": attachment_url,
        "attachments": [
            {
                "url": attachment_url,
                "name": filename
            }
        ]
    }

    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json"
    }

    if PMS_ACCESS_TOKEN:
        headers["Authorization"] = f"Bearer {PMS_ACCESS_TOKEN}"
    else:
        logger.warning(
            "PMS_ACCESS_TOKEN not set. Running in simulation/mock mode for /api/email/send."
        )
        # Simulate successful dispatch if no token configured
        return {
            "success": True,
            "mode": "simulated",
            "message": f"Simulated email sent to {to_email}",
            "attachment_url": attachment_url,
            "endpoint": endpoint
        }

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.post(endpoint, json=payload, headers=headers)
            
            if response.status_code >= 200 and response.status_code < 300:
                try:
                    data = response.json()
                except Exception:
                    data = {"raw": response.text}
                return {
                    "success": True,
                    "status_code": response.status_code,
                    "data": data,
                    "attachment_url": attachment_url
                }
            else:
                logger.error(f"PMS email API returned error status {response.status_code}: {response.text}")
                return {
                    "success": False,
                    "status_code": response.status_code,
                    "error": response.text or f"HTTP {response.status_code}",
                    "attachment_url": attachment_url
                }

    except httpx.RequestError as exc:
        logger.error(f"Exception connecting to PMS API ({endpoint}): {exc}")
        return {
            "success": False,
            "error": f"Failed to connect to PMS API: {str(exc)}",
            "attachment_url": attachment_url
        }

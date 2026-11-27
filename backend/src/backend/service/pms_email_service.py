import logging
from html import escape
import httpx
from typing import Dict, Any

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
    Delivery is never simulated: missing PMS configuration is reported as failure.
    """
    if not PMS_API_BASE_URL:
        return {
            "success": False,
            "error": "HotelMate_PMS_BASE_URL is not configured; transcript email was not sent.",
            "attachment_url": attachment_url,
        }
    if not PMS_ACCESS_TOKEN:
        return {
            "success": False,
            "error": "HotelMate_PMS_ACCESS_TOKEN is not configured; transcript email was not sent.",
            "attachment_url": attachment_url,
        }

    endpoint = f"{PMS_API_BASE_URL}/api/email/send"

    filename = f"{hotel_name}-chat-transcript.txt" if hotel_name else "chat-transcript.txt"
    escaped_body = escape(body).replace("\n", "<br>")
    escaped_attachment_url = escape(attachment_url, quote=True)
    html_body = (
        f"<p>{escaped_body}</p>"
        f'<p><a href="{escaped_attachment_url}">View or download chat transcript</a></p>'
    )
    payload = {
        "toEmail": to_email,
        "ToEmail": to_email,
        "to": to_email,
        "recipient": to_email,
        "subject": subject,
        "Subject": subject,
        "body": body,
        "Body": body,
        "html": html_body,
        "HtmlBody": html_body,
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
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.post(endpoint, json=payload, headers=headers)
            
            if response.status_code >= 200 and response.status_code < 300:
                try:
                    data = response.json()
                except ValueError:
                    data = {"raw": response.text}
                if isinstance(data, dict) and data.get("success") is False:
                    return {
                        "success": False,
                        "status_code": response.status_code,
                        "error": data.get("error") or data.get("message") or "PMS reported email delivery failure.",
                        "data": data,
                        "attachment_url": attachment_url,
                    }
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

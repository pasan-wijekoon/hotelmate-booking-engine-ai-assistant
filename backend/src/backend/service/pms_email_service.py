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
    hotel_name: str = "HotelMate",
    view_url: str = ""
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
            "error": "cannot send transcript email",
            "attachment_url": attachment_url,
        }

    endpoint = f"{PMS_API_BASE_URL}/api/email/send"

    filename = f"{hotel_name}-chat-transcript.txt" if hotel_name else "chat-transcript.txt"
    escaped_body = escape(body).replace("\n", "<br>")
    escaped_attachment_url = escape(attachment_url, quote=True)
    escaped_view_url = escape(view_url or attachment_url, quote=True)
    escaped_hotel = escape(hotel_name or "HotelMate")
    # Table layout and inline styles render more consistently across email clients.
    html_body = (
        '<!doctype html><html><body style="margin:0;padding:0;background-color:#f3f6fa;font-family:Arial,Helvetica,sans-serif;color:#243247">'
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="background-color:#f3f6fa"><tr><td align="center" style="padding:24px 12px">'
        '<table role="presentation" width="600" cellpadding="0" cellspacing="0" border="0" style="width:100%;max-width:600px;background-color:#ffffff;border:1px solid #e5ebf1">'
        '<tr><td style="padding:22px 28px;background-color:#12304a;color:#ffffff;font-size:22px;font-weight:bold">HotelMate</td></tr>'
        f'<tr><td style="padding:28px;font-size:15px;line-height:24px"><p style="margin:0 0 12px;color:#63758a">{escaped_hotel}</p>'
        f'<div>{escaped_body}</div>'
        '<p style="margin:24px 0 8px;font-weight:bold">Your transcript</p>'
        f'<table role="presentation" cellpadding="0" cellspacing="0" border="0" style="margin:0 0 12px"><tr><td bgcolor="#087e8b" style="background-color:#087e8b;padding:12px 20px"><a href="{escaped_view_url}" style="color:#ffffff;text-decoration:none;font-weight:bold">View your transcript</a></td></tr></table>'
        f'<p style="margin:0 0 24px"><a href="{escaped_attachment_url}" style="color:#087e8b">Download your Transcript</a></p>'
        '<p style="margin:0">Best regards,<br>HotelMate Team</p>'
        '</td></tr></table></td></tr></table></body></html>'
    )
    payload = {
        "toEmail": to_email,
        "ToEmail": to_email,
        "to": to_email,
        "recipient": to_email,
        "subject": subject,
        "Subject": subject,
        # PMS send-simple contract confirms body + isHtml; send the rendered
        # template in that field so the provider does not fall back to plain text.
        "body": html_body,
        "Body": html_body,
        "text": body,
        "TextBody": body,
        "html": html_body,
        "HtmlBody": html_body,
        "isHtml": True,
        "IsHtml": True,
        "is_html": True,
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
            "error": f"Failed to connect: {str(exc)}",
            "attachment_url": attachment_url
        }

import type { ChatMessage } from '../types/chat';

const BACKEND_API_BASE_URL = import.meta.env.VITE_BACKEND_API_BASE_URL || 'http://localhost:8000';

export interface EmailTranscriptResponse {
  success: boolean;
  transcript_id: string;
  view_url: string;
  download_url: string;
  email_result: {
    success: boolean;
    mode?: string;
    message?: string;
    attachment_url?: string;
    [key: string]: unknown;
  };
}

/**
 * Sends the chat transcript to backend:
 * 1. Formats, uploads & saves the chat transcript.
 * 2. Gets back transcript serving URL.
 * 3. Delivers email to guest via PMS email API with the transcript link.
 */
export const sendChatTranscriptApi = async (
  email: string,
  messages: ChatMessage[],
  sessionTitle = 'HotelMate Chat',
  hotelName = 'HotelMate'
): Promise<EmailTranscriptResponse> => {
  const payload = {
    email,
    messages: messages.map(m => ({
      role: m.role === 'user' ? 'user' : 'assistant',
      text: m.text,
      t: m.t
    })),
    session_title: sessionTitle,
    hotel_name: hotelName
  };

  const response = await fetch(`${BACKEND_API_BASE_URL}/api/chat/email-transcript`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      Accept: 'application/json'
    },
    body: JSON.stringify(payload)
  });

  if (!response.ok) {
    let errorMsg = `Server error (${response.status})`;
    try {
      const errData = await response.json();
      if (errData.detail) {
        errorMsg = typeof errData.detail === 'string' ? errData.detail : JSON.stringify(errData.detail);
      }
    } catch {
      // ignore json parse error
    }
    throw new Error(errorMsg);
  }

  return response.json();
};

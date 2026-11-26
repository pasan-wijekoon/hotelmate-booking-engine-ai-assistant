import type { ChatMessage } from '../types/chat';
import { generateTranscriptText } from '../utils/formatters';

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


export const sendChatTranscriptApi = async (
  email: string,
  messages: ChatMessage[],
  sessionTitle = 'HotelMate Chat',
  hotelName = 'HotelMate',
  hotelId?: number
): Promise<EmailTranscriptResponse> => {
  const payload = {
    email,
    messages: messages.map(m => ({
      role: m.role === 'user' ? 'user' : 'assistant',
      text: m.text,
      t: m.t
    })),
    session_title: sessionTitle,
    hotel_name: hotelName,
    hotel_id: hotelId,
    transcript_text: generateTranscriptText(messages, sessionTitle, hotelName)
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

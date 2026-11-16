import type { ChatMessage } from '../types/chat';

const BACKEND_BASE = (import.meta.env.VITE_BACKEND_API_URL || 'http://localhost:8000').replace(/\/+$/, '');

export async function requestAssistantReply(
  hotelId: number,
  sessionId: string,
  messages: ChatMessage[],
  signal: AbortSignal
): Promise<string> {
  const response = await fetch(`${BACKEND_BASE}/api/chat/generate`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    signal,
    body: JSON.stringify({
      hotel_id: hotelId,
      session_id: sessionId,
      messages: messages.map(message => ({
        role: message.role === 'user' ? 'user' : 'model',
        content: message.text,
      })),
    }),
  });

  const data: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = typeof data === 'object' && data !== null && 'detail' in data
      ? String(data.detail)
      : `Chat service request failed (${response.status}).`;
    throw new Error(detail);
  }

  if (typeof data !== 'object' || data === null || !('reply' in data) || typeof data.reply !== 'string' || !data.reply.trim()) {
    throw new Error('Chat service returned an invalid response.');
  }
  return data.reply;
}

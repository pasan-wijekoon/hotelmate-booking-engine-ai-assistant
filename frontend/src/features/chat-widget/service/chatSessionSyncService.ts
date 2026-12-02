import { BACKEND_API_BASE_URL } from '../../../config/backendApi';
import type { ChatMessage } from '../types/chat';
import type { ChatSession } from '../types/chat';
const BACKEND_BASE = BACKEND_API_BASE_URL;

export async function submitSessionRating(hotelId: number, sessionId: string, rating: number, ratingComment: string): Promise<void> {
  const res = await fetch(`${BACKEND_BASE}/api/chat-sessions/${encodeURIComponent(sessionId)}/rating`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ hotel_id: hotelId, rating, rating_comment: ratingComment.trim() || null }),
  });
  if (!res.ok) throw new Error(res.status === 409 ? 'This chat has already been rated.' : 'Could not submit rating.');
}

export interface RemoteSession {
  _id?: string;
  hotel_id: number;
  session_id: string;
  email?: string | null;
  started_at: string;
  messages: Array<{
    role: 'guest' | 'assistant';
    content: string;
    created_at: string;
  }>;
}

export async function createSessionOnBackend(hotelId: number, session: ChatSession): Promise<boolean> {
  try {
    const res = await fetch(`${BACKEND_BASE}/api/chat-sessions`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        session_id: session.id,
        hotel_id: hotelId,
        email: session.email,
        started_at: new Date(session.created).toISOString(),
        messages: session.msgs.map(message => ({
          role: message.role === 'user' ? 'guest' : 'assistant',
          content: message.text,
          t: message.t,
        })),
      }),
    });
    return res.ok;
  } catch (err) {
    console.warn(`[chatSync] Could not sync session ${session.id}:`, err);
    return false;
  }
}

export async function syncSessionToBackend(hotelId: number, session: ChatSession): Promise<boolean> {
  try {
    const res = await fetch(`${BACKEND_BASE}/api/chat-sessions/${encodeURIComponent(session.id)}`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        hotel_id: hotelId,
        ...(session.email ? { email: session.email } : {}),
        started_at: new Date(session.created).toISOString(),
        messages: session.msgs.map(message => ({
          role: message.role === 'user' ? 'guest' : 'assistant',
          content: message.text,
          t: message.t,
        })),
      }),
    });
    return res.ok;
  } catch (err) {
    console.warn(`[chatSync] Could not sync session ${session.id}:`, err);
    return false;
  }
}

export async function updateSessionEmailOnBackend(hotelId: number, sessionId: string, email: string): Promise<void> {
  const res = await fetch(`${BACKEND_BASE}/api/chat-sessions/${encodeURIComponent(sessionId)}/email`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ hotel_id: hotelId, email }),
  });
  if (!res.ok) throw new Error(`Could not update chat email (${res.status}).`);
}

/**
 * Append a single message directly to the backend database.
 */
export async function appendMessageToBackend(
  hotelId: number,
  sessionId: string,
  message: ChatMessage
): Promise<boolean> {
  try {
    const payload = {
      hotel_id: hotelId,
      role: message.role === 'user' ? 'guest' : 'assistant',
      content: message.text,
      t: message.t,
    };

    const res = await fetch(`${BACKEND_BASE}/api/chat-sessions/${encodeURIComponent(sessionId)}/messages`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
      },
      body: JSON.stringify(payload),
    });

    return res.ok;
  } catch (err) {
    console.warn(`[chatSync] Could not append message to session ${sessionId}:`, err);
    return false;
  }
}

/**
 * Delete a chat session from backend database.
 */
export async function deleteSessionFromBackend(
  hotelId: number,
  sessionId: string
): Promise<boolean> {
  try {
    const res = await fetch(`${BACKEND_BASE}/api/chat-sessions/${encodeURIComponent(sessionId)}?hotel_id=${hotelId}`, {
      method: 'DELETE',
    });
    return res.ok;
  } catch (err) {
    console.warn(`[chatSync] Could not delete session ${sessionId}:`, err);
    return false;
  }
}

/**
 * Fetch all sessions for a hotel (used by Control Panel).
 */
export async function fetchHotelChatSessions(
  hotelId: number,
  limit: number = 50,
  skip: number = 0
): Promise<RemoteSession[]> {
  const res = await fetch(`${BACKEND_BASE}/api/chat-sessions?hotel_id=${hotelId}&limit=${limit}&skip=${skip}`);
  if (!res.ok) {
    throw new Error(`Failed to load chat sessions: ${res.statusText}`);
  }
  const data = await res.json();
  return data.sessions || [];
}

/**
 * Fetch a single session by ID.
 */
export async function fetchHotelChatSessionById(
  hotelId: number,
  sessionId: string
): Promise<RemoteSession | null> {
  const res = await fetch(`${BACKEND_BASE}/api/chat-sessions/${encodeURIComponent(sessionId)}?hotel_id=${hotelId}`);
  if (!res.ok) {
    if (res.status === 404) return null;
    throw new Error(`Failed to load chat session: ${res.statusText}`);
  }
  const data = await res.json();
  return data.session || null;
}

/**
 * Service to connect frontend chat widget with the backend SSE stream /api/chat/stream
 */

const API_BASE_URL = (
  import.meta.env.VITE_BACKEND_API_BASE_URL
  || import.meta.env.VITE_BACKEND_API_URL
  || 'http://localhost:5000'
).replace(/\/+$/, '');
const STREAM_IDLE_TIMEOUT_MS = 30_000;
const STREAM_TOTAL_TIMEOUT_MS = 90_000;

export interface SSEStreamCallbacks {
  onStatus?: (label: string) => void;
  onReplyChunk?: (chunk: string) => void;
  onUIEvent?: (payload: any) => void;
  onError?: (err: { code?: string; message: string }) => void;
  onDone?: () => void;
}

export async function streamChatReply(
  hotelId: number,
  sessionId: string,
  message: string,
  callbacks: SSEStreamCallbacks,
  signal?: AbortSignal
): Promise<void> {
  const controller = new AbortController();
  const onAbort = () => controller.abort();
  signal?.addEventListener('abort', onAbort);
  let idleTimer: ReturnType<typeof setTimeout> | undefined;
  let totalTimer: ReturnType<typeof setTimeout> | undefined;
  let timedOut = false;
  let timeoutCode: 'stream_idle_timeout' | 'llm_timeout' = 'llm_timeout';
  const resetIdle = () => {
    if (idleTimer) clearTimeout(idleTimer);
    idleTimer = setTimeout(() => {
      timedOut = true;
      timeoutCode = 'stream_idle_timeout';
      controller.abort();
    }, STREAM_IDLE_TIMEOUT_MS);
  };
  totalTimer = setTimeout(() => {
    timedOut = true;
    timeoutCode = 'llm_timeout';
    controller.abort();
  }, STREAM_TOTAL_TIMEOUT_MS);
  resetIdle();
  let sawDone = false;
  let sawError = false;
  try {
  const response = await fetch(`${API_BASE_URL}/api/chat/stream`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      Accept: 'text/event-stream',
    },
    body: JSON.stringify({
      hotel_id: hotelId,
      session_id: sessionId,
      message,
    }),
    signal: controller.signal,
  });

  if (!response.ok) {
    let errorDetail = 'Failed to connect to chat stream';
    try {
      const data = await response.json();
      errorDetail = data.detail || errorDetail;
    } catch {
      // ignore
    }
    throw new Error(errorDetail);
  }

  if (!response.body) {
    throw new Error('ReadableStream not supported on this browser.');
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    resetIdle();

    buffer += decoder.decode(value, { stream: true });
    const lines = buffer.split('\n\n');
    buffer = lines.pop() || '';

    for (const rawEvent of lines) {
      if (!rawEvent.trim()) continue;
      const eventLines = rawEvent.split('\n');
      let eventType = 'message';
      let eventData = '';

      for (const el of eventLines) {
        if (el.startsWith('event: ')) {
          eventType = el.slice(7).trim();
        } else if (el.startsWith('data: ')) {
          eventData = el.slice(6).trim();
        }
      }

      if (!eventData) continue;
      try {
        const parsed = JSON.parse(eventData);
        if (eventType === 'status' && callbacks.onStatus) {
          callbacks.onStatus(parsed.label);
        } else if (eventType === 'reply' && callbacks.onReplyChunk) {
          callbacks.onReplyChunk(parsed.text || '');
        } else if (eventType === 'ui' && callbacks.onUIEvent) {
          callbacks.onUIEvent(parsed);
        } else if (eventType === 'error' && callbacks.onError) {
          sawError = true;
          callbacks.onError(parsed);
        } else if (eventType === 'done') {
          sawDone = true;
        }
      } catch {
        // ignore parse error on incomplete chunks
      }
    }
  }

  if (timedOut && callbacks.onError) {
    callbacks.onError({
      code: 'stream_idle_timeout',
      message: 'The chat stream timed out.',
    });
  } else if (!sawDone && !sawError && callbacks.onError) {
    callbacks.onError({
      code: 'stream_incomplete',
      message: 'Connection closed before a reply was completed.',
    });
  } else if (sawDone && callbacks.onDone) {
    callbacks.onDone();
  }
  } catch (error) {
    if (timedOut && callbacks.onError) {
      callbacks.onError({
        code: timeoutCode,
        message: 'The assistant took too long to respond.',
      });
      return;
    }
    throw error;
  } finally {
    if (idleTimer) clearTimeout(idleTimer);
    if (totalTimer) clearTimeout(totalTimer);
    signal?.removeEventListener('abort', onAbort);
  }
}

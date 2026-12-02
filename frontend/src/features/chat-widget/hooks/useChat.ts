import { useState, useEffect, useRef, useCallback } from 'react';
import type { ChatSession, ChatMessage, ChatConfig } from '../types/chat';
import { DEFAULT_CONFIG } from '../types/chat';
import { loadChatData, saveChatData, createNewSession } from '../service/chatStorage';
import { streamChatReply } from '../service/chatStreamService';
import { generateId, autoGenerateTitle } from '../utils/formatters';
import { getSecurePaymentUrl } from '../utils/payment';
import {
  createSessionOnBackend,
  deleteSessionFromBackend,
  syncSessionToBackend,
  updateSessionEmailOnBackend,
} from '../service/chatSessionSyncService';

interface UseChatOptions {
  config?: ChatConfig;
  onAssistantMessageFinished?: () => void;
}

export const useChat = ({
  config = DEFAULT_CONFIG,
  onAssistantMessageFinished
}: UseChatOptions = {}) => {
  const [data, setData] = useState(() => loadChatData(config.storeKey));
  const [isBusy, setIsBusy] = useState(false);
  const [streamingMessage, setStreamingMessage] = useState<ChatMessage | null>(null);

  const abortControllerRef = useRef<AbortController | null>(null);
  const streamingSessionIdRef = useRef<string | null>(null);

  // Sync to localStorage whenever data changes
  useEffect(() => {
    saveChatData(data, config.storeKey);
  }, [data, config.storeKey]);

  const activeSession = data.sessions.find(s => s.id === data.active) || data.sessions[0];
  const messages = activeSession ? activeSession.msgs : [];

  useEffect(() => {
    if (!activeSession?.email || activeSession.msgs.some(message => message.role === 'user')) return;
    void syncSessionToBackend(config.hotelId, activeSession);
  }, [activeSession, config.hotelId]);

  // Keep the visible opening greeting in sync after the server config loads.
  // Only replace it while the active session is still greeting-only.
  useEffect(() => {
    if (!activeSession || !config.greeting) return;
    const greeting = activeSession.msgs.find(message => message.greet);
    if (!greeting || greeting.text === config.greeting) return;
    if (activeSession.msgs.some(message => message.role === 'user')) return;

    setData(prev => ({
      ...prev,
      sessions: prev.sessions.map(session => session.id !== activeSession.id ? session : {
        ...session,
        updated: Date.now(),
        msgs: session.msgs.map(message => message.id === greeting.id
          ? { ...message, text: config.greeting }
          : message),
      }),
    }));
  }, [activeSession, config.greeting]);

  const updateActiveSession = useCallback(
    (updater: (session: ChatSession) => ChatSession) => {
      setData(prev => {
        const nextSessions = prev.sessions.map(s => {
          if (s.id === prev.active) {
            const updated = updater(s);
            updated.updated = Date.now();
            if (!updated.custom) {
              updated.title = autoGenerateTitle(updated.msgs);
            }
            return updated;
          }
          return s;
        });
        return { ...prev, sessions: nextSessions };
      });
    },
    []
  );

  const switchSession = useCallback(
    (id: string) => {
      if (isBusy) return;
      setData(prev => {
        if (!prev.sessions.some(s => s.id === id)) return prev;
        return { ...prev, active: id };
      });
    },
    [isBusy]
  );

  const createNewChat = useCallback(async (email?: string) => {
    if (isBusy) return;
    // If the active chat has no user messages yet, just keep it
    if (!messages.some(m => m.role === 'user')) {
      return;
    }
    const newSession = { ...createNewSession(config.greeting), ...(email ? { email } : {}) };
    if (email && !(await createSessionOnBackend(config.hotelId, newSession))) {
      throw new Error('Could not create the chat session. Please try again.');
    }
    setData(prev => ({
      active: newSession.id,
      sessions: [newSession, ...prev.sessions]
    }));
  }, [isBusy, messages, config.greeting, config.hotelId]);

  const updateSessionEmail = useCallback(async (sessionId: string, email: string) => {
    const session = data.sessions.find(item => item.id === sessionId);
    if (!session) throw new Error('Could not find this chat session. Please try again.');
    if (session.email) {
      await updateSessionEmailOnBackend(config.hotelId, sessionId, email);
    } else if (!(await createSessionOnBackend(config.hotelId, { ...session, email }))) {
      throw new Error('Could not create the chat session. Please try again.');
    }
    setData(prev => ({
      ...prev,
      sessions: prev.sessions.map(item => item.id === sessionId ? { ...item, email } : item),
    }));
  }, [config.hotelId, data.sessions]);


  const deleteSession = useCallback((id: string) => {
    if (streamingSessionIdRef.current === id) {
      abortControllerRef.current?.abort();
      streamingSessionIdRef.current = null;
      setStreamingMessage(null);
      setIsBusy(false);
    }
    setData(prev => {
      let filtered = prev.sessions.filter(s => s.id !== id);
      if (!filtered.length) {
        filtered = [createNewSession()];
      }
      const newActive = filtered.some(s => s.id === prev.active)
        ? prev.active
        : filtered[0].id;
      return { active: newActive, sessions: filtered };
    });
    // Remove from database
    deleteSessionFromBackend(config.hotelId, id);
  }, [config.hotelId]);

  const renameSession = useCallback((id: string, name: string) => {
    const trimmed = name.trim().slice(0, 60);
    setData(prev => ({
      ...prev,
      sessions: prev.sessions.map(s => {
        if (s.id === id) {
          return {
            ...s,
            custom: !!trimmed,
            title: trimmed || autoGenerateTitle(s.msgs)
          };
        }
        return s;
      })
    }));
  }, []);

  const stopResponse = useCallback(() => {
    if (abortControllerRef.current) {
      abortControllerRef.current.abort();
    }
  }, []);

  const sendMessage = useCallback(
    async (text: string) => {
      const trimmed = text.trim();
      if (!trimmed || isBusy) return;

      const userMsg: ChatMessage = {
        id: generateId(),
        role: 'user',
        text: trimmed,
        t: Date.now()
      };

      // Append user message
      updateActiveSession(session => ({
        ...session,
        msgs: [...session.msgs, userMsg]
      }));

      setIsBusy(true);

      const liveMessage: ChatMessage = {
        id: generateId(),
        role: 'bot',
        text: '',
        t: Date.now()
      };
      setStreamingMessage(liveMessage);

      const controller = new AbortController();
      abortControllerRef.current = controller;
      const sessionId = activeSession?.id || generateId();
      streamingSessionIdRef.current = sessionId;

      let isAborted = false;
      let hasError = false;
      let errorMessage = '';
      let errorCode = '';

      try {
        await streamChatReply(
          config.hotelId,
          sessionId,
          userMsg.text,
          {
            onReplyChunk: (chunk: string) => {
              liveMessage.text += chunk;
              setStreamingMessage({ ...liveMessage });
            },
            onUIEvent: (payload: unknown) => {
              if (!payload || typeof payload !== 'object') return;
              const event = payload as Record<string, unknown>;
              if (event.type !== 'hotelmate.payment.link' || event.status !== 'pending') return;
              const paymentUrl = getSecurePaymentUrl(event.payment_url);
              if (!paymentUrl) return;
              liveMessage.paymentUrl = paymentUrl;
              liveMessage.paymentStatus = 'pending';
              liveMessage.paymentTrackingStatus = (
                event.tracking_status === 'started' ? 'started' : 'unavailable'
              );
              setStreamingMessage({ ...liveMessage });
            },
            onError: (err) => {
              hasError = true;
              errorCode = err.code || 'stream_error';
              errorMessage = err.message || 'Stream error';
              
              // Log for debugging
              console.error(`[Chat] LLM Error: ${errorCode} - ${errorMessage}`);
            },
          },
          controller.signal
        );      } catch (err: unknown) {
        if ((err as Error)?.name === 'AbortError' || controller.signal.aborted) {
          isAborted = true;
        } else {
          hasError = true;
          errorMessage = err instanceof Error ? err.message : 'Please try again.';
        }
      } finally {
        // A user stop also aborts the request, but should still reach the
        // stopped-response UI below. Only session deletion invalidates it.
        const requestWasInvalidated = streamingSessionIdRef.current !== sessionId;
        if (abortControllerRef.current === controller) {
          abortControllerRef.current = null;
          if (!requestWasInvalidated) streamingSessionIdRef.current = null;
        }
        if (requestWasInvalidated) return;
      }

      // Deleting the owning session clears its id before the aborted request settles.
      // In that case do not let this request's finally path overwrite newer UI state.

      let tag: 'Stopped' | 'Interrupted' | undefined;
      if (hasError) {
        if (liveMessage.text.trim()) {
          tag = 'Interrupted';
        } else {
          // Map error codes to user-friendly messages
          const errorMessages: Record<string, string> = {
            'llm_timeout': 'The AI is taking longer than usual. Please try again.',
            'llm_auth': 'Service configuration error. Please contact support.',
            'llm_auth_error': 'Service configuration error. Please contact support.',
            'llm_rate_limit': 'Too many requests right now. Please wait a moment and try again.',
            'llm_unavailable': 'AI service temporarily unavailable. Please try again shortly.',
            'llm_server_error': 'The AI service is experiencing issues. Please try again shortly.',
            'llm_error': 'AI service error. Please try again or contact support.',
            'worker_error': 'Service error. Please try again.',
            'stream_error': 'Connection error. Please try again.',
            'stream_idle_timeout': 'The assistant is taking too long. Please try again.',
            'stream_incomplete': 'The connection closed before a reply was completed.',
          };
          
          liveMessage.text = errorMessages[errorCode] || errorMessage || 'Please try again.';
        }
      } else if (isAborted) {
        if (liveMessage.text.trim()) {
          tag = 'Stopped';
        } else {
          liveMessage.text = 'Response stopped.';
        }
      }

      if (!hasError && !isAborted && !liveMessage.text.trim()) {
        liveMessage.text = "I couldn't get a reply just now. Please try again.";
      }

      setStreamingMessage(null);
      setIsBusy(false);

      if (liveMessage.text.trim()) {
        const finalMsg: ChatMessage = {
          ...liveMessage,
          tag
        };
        updateActiveSession(session => ({
          ...session,
          msgs: [...session.msgs, finalMsg]
        }));

        if (!isAborted && !hasError && onAssistantMessageFinished) {
          onAssistantMessageFinished();
        }
      }
    },
    [isBusy, updateActiveSession, activeSession, config.hotelId, onAssistantMessageFinished]
  );

  return {
    sessions: data.sessions,
    activeSessionId: data.active,
    activeSession,
    messages,
    isBusy,
    streamingMessage,
    sendMessage,
    stopResponse,
    createNewChat,
    updateSessionEmail,
    switchSession,
    deleteSession,
    renameSession,
  };
};

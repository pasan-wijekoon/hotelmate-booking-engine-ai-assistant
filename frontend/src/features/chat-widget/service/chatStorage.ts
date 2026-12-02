import type { ChatSession, ChatStorageData } from '../types/chat';
import { DEFAULT_CONFIG } from '../types/chat';
import { generateId } from '../utils/formatters';

export const CHAT_EMAIL_STORAGE_KEY = 'hm-chat-email';

export const loadChatEmail = (): string => {
  try {
    return localStorage.getItem(CHAT_EMAIL_STORAGE_KEY)?.trim() || '';
  } catch {
    return '';
  }
};

export const saveChatEmail = (email: string): void => {
  try {
    localStorage.setItem(CHAT_EMAIL_STORAGE_KEY, email);
  } catch (err) {
    console.error('Failed to save chat email to localStorage', err);
  }
};

export const createNewSession = (greeting: string = DEFAULT_CONFIG.greeting): ChatSession => ({
  id: generateId(),
  title: 'New chat',
  created: Date.now(),
  updated: Date.now(),
  msgs: [
    {
      id: generateId(),
      role: 'bot',
      text: greeting,
      t: Date.now(),
      greet: true
    }
  ]
});

export const loadChatData = (storeKey: string = DEFAULT_CONFIG.storeKey): ChatStorageData => {
  let data: ChatStorageData | null = null;
  try {
    const raw = localStorage.getItem(storeKey);
    if (raw) {
      data = JSON.parse(raw);
    }
  } catch {
    data = null;
  }

  if (!data || !Array.isArray(data.sessions) || !data.sessions.length) {
    const initialSession = createNewSession();
    // Check for previous v1 chat migration if exists
    try {
      const old = JSON.parse(localStorage.getItem('hm-chat-v1') || '[]');
      if (Array.isArray(old) && old.length) {
        initialSession.msgs = old;
      }
    } catch {
      // ignore migration error
    }
    data = { active: initialSession.id, sessions: [initialSession] };
  }

  // Ensure all messages have IDs
  data.sessions.forEach(s => {
    s.msgs.forEach(m => {
      if (!m.id) m.id = generateId();
    });
  });

  if (!data.sessions.some(s => s.id === data.active)) {
    data.active = data.sessions[0].id;
  }

  return data;
};

export const saveChatData = (data: ChatStorageData, storeKey: string = DEFAULT_CONFIG.storeKey): void => {
  try {
    localStorage.setItem(storeKey, JSON.stringify(
      data,
      (key, value) => ['paymentUrl', 'paymentStatus', 'paymentTrackingStatus'].includes(key)
        ? undefined
        : value
    ));
  } catch (err) {
    console.error('Failed to save chat data to localStorage', err);
  }
};

import type { ChatMessage } from '../types/chat';

export const generateId = (): string =>
  Date.now().toString(36) + Math.random().toString(36).slice(2, 7);

export const formatTime = (timestamp: number): string =>
  new Date(timestamp).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });

export const formatRelativeDate = (timestamp: number): string => {
  const date = new Date(timestamp);
  const today = new Date();
  if (date.toDateString() === today.toDateString()) {
    return formatTime(timestamp);
  }
  return date.toLocaleDateString([], { month: 'short', day: 'numeric' });
};

export const autoGenerateTitle = (msgs: { role: string; text: string }[]): string => {
  const firstUserMsg = msgs.find(m => m.role === 'user');
  return firstUserMsg ? firstUserMsg.text.slice(0, 40) : 'New chat';
};

export const generateTranscriptText = (
  messages: ChatMessage[],
  sessionTitle?: string
): string => {
  const timestamp = new Date().toLocaleString();
  const headerLines = [
    '========================================',
    'Chat Transcript',
    `Exported: ${timestamp}`,
    sessionTitle ? `Session: ${sessionTitle}` : '',
    '========================================\n'
  ].filter(Boolean);

  const body = messages
    .map(m => {
      const roleName = m.role === 'user' ? 'You' : 'Assistant';
      const time = formatTime(m.t);
      return `[${time}] ${roleName}:\n${m.text}\n`;
    })
    .join('\n');

  return `${headerLines.join('\n')}\n${body}`;
};

export const exportChatAsTxt = (content: string, filename = 'hotelmate-transcript.txt'): void => {
  const blob = new Blob([content], { type: 'text/plain;charset=utf-8' });
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
  URL.revokeObjectURL(url);
};


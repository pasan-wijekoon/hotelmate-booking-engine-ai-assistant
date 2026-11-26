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

export const maskCardNumbers = (text: string): string =>
  text.replace(/(?:\d[\s.-]*?){13,19}/g, match => {
    const digits = match.replace(/\D/g, '');
    return digits.length >= 13 && digits.length <= 19
      ? `**** **** **** ${digits.slice(-4)}`
      : match;
  });

const formatTranscriptTimestamp = (timestamp: number): string => {
  const date = timestamp ? new Date(timestamp) : new Date(Number.NaN);
  if (Number.isNaN(date.getTime())) {
    return new Date().toISOString().replace('T', ' ').replace(/\.\d{3}Z$/, ' UTC');
  }

  const pad = (value: number) => String(value).padStart(2, '0');
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}:${pad(date.getSeconds())}`;
};

export const generateTranscriptText = (
  messages: ChatMessage[],
  sessionTitle?: string,
  hotelName = 'HotelMate'
): string => {
  const timestamp = new Date().toISOString().replace('T', ' ').replace(/\.\d{3}Z$/, ' UTC');
  const activeHotel = hotelName || '';
  const headerTitle = activeHotel ? `${activeHotel} - Chat Transcript` : 'Chat Transcript';
  const assistantName = activeHotel ? `${activeHotel} Assistant` : 'Assistant';
  const headerLines = [
    '========================================',
    headerTitle,
    `Session: ${maskCardNumbers(sessionTitle || 'HotelMate Chat')}`,
    `Exported: ${timestamp}`,
    '========================================\n'
  ];

  const body = messages.map(message => {
    const sender = ['user', 'guest'].includes(message.role.toLowerCase()) ? 'Guest' : assistantName;
    const text = maskCardNumbers(message.text)
      .replace(/\b(cvv|cvc|security\s*code)[:=\s]+(\d{3,4})\b/gi, '$1: ***');
    return `[${formatTranscriptTimestamp(message.t)}] ${sender}:\n${text}\n`;
  }).join('\n');

  const footer = [
    '',
    '',
    '----------------------------------------',
    activeHotel ? `Thank you for contacting ${activeHotel}.` : 'Thank you for reaching out.',
    activeHotel
      ? `For privacy or booking inquiries, please contact ${activeHotel} support.`
      : 'For privacy or booking inquiries, please contact support.',
    '----------------------------------------'
  ];

  return `${headerLines.join('\n')}\n${body}${footer.join('\n')}`;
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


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

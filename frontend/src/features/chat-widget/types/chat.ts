export type MessageRole = 'user' | 'bot';

export interface ChatMessage {
  id: string;
  role: MessageRole;
  text: string;
  t: number;
  greet?: boolean;
  tag?: 'Stopped' | 'Interrupted' | string;
  paymentUrl?: string;
  paymentStatus?: 'pending';
  paymentTrackingStatus?: 'started' | 'unavailable';
}

export interface ChatSession {
  id: string;
  title: string;
  created: number;
  updated: number;
  custom?: boolean;
  email?: string;
  msgs: ChatMessage[];
}

export interface ChatStorageData {
  active: string;
  sessions: ChatSession[];
}

export interface ChatConfig {
  greeting: string;
  chips: string[];
  storeKey: string;
  soundKey: string;
  hotelId: number;
}

export const DEFAULT_CONFIG: ChatConfig = {
  greeting: "Hi, I can help with room availability, rates, bookings and hotel policies. What do you need?",
  chips: [
    "Check room availability",
    "Cancellation policy",
    "Check-in and check-out times"
  ],
  storeKey: "hm-chat",
  soundKey: "hm-sound",
  hotelId: Number(import.meta.env.VITE_DEFAULT_HOTEL_ID || 1),
};

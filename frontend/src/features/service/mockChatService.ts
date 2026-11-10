interface DemoRule {
  pattern: RegExp;
  response: string;
}

const DEMO_RULES: DemoRule[] = [
  {
    pattern: /availab|room|book|stay|rate|price/i,
    response: 'To check availability I need your dates and the number of guests. For example: "2 adults, 14 to 17 December".'
  },
  {
    pattern: /cancel|refund|change/i,
    response: "Cancellation rules depend on the rate you booked. Share your booking reference and I'll look up the terms for that reservation."
  },
  {
    pattern: /check.?in|check.?out|time|early|late/i,
    response: "Check-in starts at 2:00 pm and check-out is by 11:00 am. Early check-in and late check-out depend on availability."
  },
  {
    pattern: /^(hi|hello|hey)\b/i,
    response: "Hello! Ask me about room availability, cancellations, amenities, or check-in and check-out times."
  }
];

const FALLBACK_RESPONSE = "I'm not sure about that one. Try rephrasing your question and I'll have another go.";

export const getMockReply = (text: string): string => {
  const match = DEMO_RULES.find(rule => rule.pattern.test(text));
  return match ? match.response : FALLBACK_RESPONSE;
};

/**
 * Simulates an LLM streaming response by chunking the reply word by word.
 * Honors the AbortSignal to support stopping the response mid-stream.
 */
export const streamMockReply = async (
  text: string,
  onDelta: (chunk: string) => void,
  signal: AbortSignal
): Promise<void> => {
  // Simulate initial thinking/latency
  for (let i = 0; i < 12; i++) {
    if (signal.aborted) {
      const error = new Error('Aborted');
      error.name = 'AbortError';
      throw error;
    }
    await new Promise(r => setTimeout(r, 40));
  }

  const reply = getMockReply(text);
  const words = reply.match(/\S+\s*/g) || [reply];

  for (const word of words) {
    if (signal.aborted) {
      const error = new Error('Aborted');
      error.name = 'AbortError';
      throw error;
    }
    onDelta(word);
    // Realistic streaming typing jitter
    await new Promise(r => setTimeout(r, 20 + Math.random() * 35));
  }
};

/**
 * Mock email transcript delivery
 */
export const sendMockTranscript = async (
  email: string,
  _transcript: string
): Promise<{ success: boolean; message?: string }> => {
  // Simulate network request
  await new Promise(r => setTimeout(r, 800));
  if (!email || !email.includes('@')) {
    throw new Error('Invalid email address');
  }
  return { success: true };
};

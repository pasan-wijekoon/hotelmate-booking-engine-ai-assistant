import React, { useState } from 'react';
import type { ChatMessage } from '../types/chat';
import { sendChatTranscriptApi } from '../service/transcriptApiService';

interface EmailModalProps {
  isOpen: boolean;
  onClose: () => void;
  messages: ChatMessage[];
  sessionTitle?: string;
  hotelName?: string;
  hotelId?: number;
  email?: string;
  onSaveEmail?: (email: string) => Promise<void>;
}

export const EmailModal: React.FC<EmailModalProps> = ({
  isOpen,
  onClose,
  messages,
  sessionTitle,
  hotelName,
  hotelId,
  email: initialEmail = '',
  onSaveEmail,
}) => {
  const [email, setEmail] = useState(initialEmail);
  const [error, setError] = useState('');
  const [isSending, setIsSending] = useState(false);
  const [isDone, setIsDone] = useState(false);
  const [viewUrl, setViewUrl] = useState<string | null>(null);
  

  if (!isOpen) return null;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = email.trim();
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(trimmed)) {
      setError('Enter a valid email address, like name@example.com.');
      return;
    }

    setError('');
    setIsSending(true);

    try {
      if (onSaveEmail && trimmed !== initialEmail) await onSaveEmail(trimmed);
      const response = await sendChatTranscriptApi(
        trimmed,
        messages,
        sessionTitle || 'HotelMate Chat',
        hotelName || 'HotelMate',
        hotelId
      );
      setViewUrl(response.view_url || null);
      if (!response.success || !response.email_result?.success) {
        throw new Error('The email service did not confirm delivery. Please try again.');
      }
      setIsDone(true);
    } catch (err) {
      const msg = err instanceof Error ? err.message : "We couldn't send the transcript. Please try again.";
      setError(msg);
    } finally {
      setIsSending(false);
    }
  };

  const handleResetAndClose = () => {
    setEmail('');
    setError('');
    setIsDone(false);
    setIsSending(false);
    setViewUrl(null);
    onClose();
  };

  return (
    <div
      className="cw-modal"
      onMouseDown={e => {
        if (e.target === e.currentTarget) handleResetAndClose();
      }}
    >
      <form
        className={`cw-card ${isDone ? 'done' : ''}`}
        role="dialog"
        aria-modal="true"
        aria-labelledby="hmMT"
        onSubmit={handleSubmit}
        noValidate
      >
        <h2 id="hmMT">{isDone ? 'Transcript email accepted' : 'Email this chat'}</h2>
        <p id="hmMP">
          {isDone
            ? `The email service accepted the transcript for ${email}. Check your inbox or spam folder.`
            : "We'll send this conversation to the address below with a link to view or download the transcript."}
        </p>

        {isDone && viewUrl && (
          <div style={{ margin: '12px 0', fontSize: '13px' }}>
            <span>Saved transcript: </span>
            {viewUrl && (
              <a
                className="cw-link"
                href={viewUrl}
                target="_blank"
                rel="noopener noreferrer"
                style={{ textDecoration: 'underline', wordBreak: 'break-all' }}
              >
                View
              </a>
            )}
          </div>
        )}

        {!isDone && (
          <>
            <label htmlFor="hmEmail">Email address</label>
            <input
              id="hmEmail"
              type="email"
              autoComplete="email"
              placeholder="name@example.com"
              value={email}
              aria-invalid={!!error}
              autoFocus
              disabled={isSending}
              onChange={e => setEmail(e.target.value)}
            />
            {error && (
              <p className="cw-err" role="alert">
                {error}
              </p>
            )}
          </>
        )}

        <div className="cw-mact">
          <button type="button" onClick={handleResetAndClose}>
            {isDone ? 'Done' : 'Cancel'}
          </button>
          {!isDone && (
            <button
              type="submit"
              className="cw-solid"
              disabled={isSending}
            >
              {isSending ? 'Sending...' : 'Send transcript'}
            </button>
          )}
        </div>
      </form>
    </div>
  );
};

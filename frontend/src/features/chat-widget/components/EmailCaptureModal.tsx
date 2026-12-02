import React, { useState } from 'react';

interface EmailCaptureModalProps {
  isOpen: boolean;
  savedEmail: string;
  initialEmail?: string;
  forceEdit?: boolean;
  canCancel?: boolean;
  title: string;
  description: string;
  onSubmit: (email: string) => Promise<void>;
  onCancel: () => void;
}

export const EmailCaptureModal: React.FC<EmailCaptureModalProps> = ({
  isOpen,
  savedEmail,
  initialEmail = '',
  forceEdit = false,
  canCancel = false,
  title,
  description,
  onSubmit,
  onCancel,
}) => {
  const [email, setEmail] = useState(forceEdit ? initialEmail : initialEmail || savedEmail);
  const [error, setError] = useState('');
  const [isSubmitting, setIsSubmitting] = useState(false);

  if (!isOpen) return null;

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    const trimmed = email.trim();
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(trimmed)) {
      setError('Enter a valid email address, like name@example.com.');
      return;
    }
    setError('');
    setIsSubmitting(true);
    try {
      await onSubmit(trimmed);
    } catch (submitError) {
      setError(submitError instanceof Error ? submitError.message : 'Could not save your email. Please try again.');
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div className="cw-modal">
      <form className="cw-card" role="dialog" aria-modal="true" aria-labelledby="cwEmailCaptureTitle" onSubmit={submit}>
        <h2 id="cwEmailCaptureTitle">{title}</h2>
        <p>{description}</p>
        <label htmlFor="cwChatEmail">Email address</label>
        <input
          id="cwChatEmail"
          type="email"
          autoComplete="email"
          value={email}
          onChange={event => setEmail(event.target.value)}
          required
          autoFocus
        />
        {error && <p className="cw-err" role="alert">{error}</p>}
        <div className="cw-mact">
          {canCancel && <button type="button" onClick={onCancel} disabled={isSubmitting}>Cancel</button>}
          <button type="submit" className="cw-solid" disabled={isSubmitting}>
            {isSubmitting ? 'Saving…' : 'Continue'}
          </button>
        </div>
      </form>
    </div>
  );
};

import React, { useRef, useEffect } from 'react';

interface MessageInputProps {
  value: string;
  onChange: (value: string) => void;
  onSubmit: (text: string) => void;
  onStop: () => void;
  isBusy: boolean;
  maxLength?: number;
  inputRef?: React.RefObject<HTMLTextAreaElement | null>;
}

export const MessageInput: React.FC<MessageInputProps> = ({
  value,
  onChange,
  onSubmit,
  onStop,
  isBusy,
  maxLength = 1000,
  inputRef
}) => {
  const localRef = useRef<HTMLTextAreaElement | null>(null);
  const targetRef = inputRef || localRef;

  // Auto-resize textarea to fit up to ~5 lines (132px)
  useEffect(() => {
    const el = targetRef.current;
    if (!el) return;
    el.style.height = 'auto';
    el.style.height = `${Math.min(el.scrollHeight, 132)}px`;
  }, [value, targetRef]);

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (isBusy) {
      onStop();
    } else {
      onSubmit(value);
    }
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      if (!isBusy && value.trim()) {
        onSubmit(value);
      }
    }
  };

  const charCount = value.length;
  const showCount = charCount >= 800;
  const isOverLimit = charCount >= maxLength;

  return (
    <form className="cw-form" onSubmit={handleSubmit}>
      <div
        className="cw-box"
        onClick={() => targetRef.current?.focus()}
      >
        <textarea
          ref={targetRef}
          rows={1}
          placeholder="Type your question"
          aria-label="Your message"
          maxLength={maxLength}
          value={value}
          onChange={e => onChange(e.target.value)}
          onKeyDown={handleKeyDown}
        />

        <button
          className={`cw-send ${isBusy ? 'stop' : ''}`}
          type="submit"
          aria-label={isBusy ? 'Stop response' : 'Send message'}
          data-tooltip={isBusy ? 'Stop response' : 'Send message'}
          disabled={!isBusy && !value.trim()}
        >
          {isBusy ? (
            <svg
              className="cw-stop-ico"
              width="18"
              height="18"
              viewBox="0 0 24 24"
              fill="currentColor"
              aria-hidden="true"
            >
              <rect x="6.5" y="6.5" width="11" height="11" rx="2.5" />
            </svg>
          ) : (
            <svg
              className="cw-send-ico"
              width="18"
              height="18"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="2.2"
              strokeLinecap="round"
              strokeLinejoin="round"
            >
              <path d="M12 19V5M5 12l7-7 7 7" />
            </svg>
          )}
        </button>
      </div>

      <div className={`cw-count${isOverLimit ? ' cw-count-error' : ''}`}>
        {showCount ? `${charCount} / ${maxLength}` : ''}
      </div>
    </form>
  );
};

import React, { useRef, useEffect, useState, useCallback } from 'react';
import type { ChatMessage } from '../types/chat';
import { QuickChips } from './QuickChips';
import { MarkdownRenderer } from './MarkdownRenderer';
import { formatTime } from '../utils/formatters';
import { getSecurePaymentUrl } from '../utils/payment';

interface MessageListProps {
  messages: ChatMessage[];
  streamingMessage: ChatMessage | null;
  chips: string[];
  onSelectChip: (chip: string) => void;
  inputRef?: React.RefObject<HTMLTextAreaElement | null>;
}

const PaymentAction: React.FC<{
  paymentUrl?: string;
  trackingStatus?: 'started' | 'unavailable';
}> = ({ paymentUrl, trackingStatus = 'unavailable' }) => {
  const secureUrl = getSecurePaymentUrl(paymentUrl);
  if (!secureUrl) return null;

  return (
    <>
      <a
        className="cw-payment-link"
        href={secureUrl}
        target="_blank"
        rel="noopener noreferrer"
      >
        Continue to secure payment
      </a>
      <p className="cw-payment-status" role="status">
        {trackingStatus === 'started'
          ? 'Payment status: pending verification by HotelMate.'
          : 'Payment status: pending. Contact the hotel to confirm after payment.'}
      </p>
    </>
  );
};

export const MessageList: React.FC<MessageListProps> = ({
  messages,
  streamingMessage,
  chips,
  onSelectChip,
  inputRef
}) => {
  const logRef = useRef<HTMLDivElement>(null);
  const scrollbarRef = useRef<HTMLDivElement>(null);
  const thumbRef = useRef<HTMLDivElement>(null);

  const [showJump, setShowJump] = useState(false);
  const [isScrollbarActive, setIsScrollbarActive] = useState(false);

  const isAtBottomRef = useRef(true);
  const isDraggingRef = useRef(false);
  const dragStartYRef = useRef(0);
  const dragStartScrollRef = useRef(0);

  const NEAR_BOTTOM_THRESHOLD = 48;

  const checkIfAtBottom = useCallback(() => {
    const el = logRef.current;
    if (!el) return true;
    return el.scrollHeight - el.scrollTop - el.clientHeight <= NEAR_BOTTOM_THRESHOLD;
  }, []);

  const updateScrollbar = useCallback(() => {
    const el = logRef.current;
    const sb = scrollbarRef.current;
    const thumb = thumbRef.current;
    if (!el || !sb || !thumb) return;

    const maxScroll = el.scrollHeight - el.clientHeight;
    if (maxScroll <= 1) {
      setIsScrollbarActive(false);
      thumb.style.height = '0px';
      return;
    }

    setIsScrollbarActive(true);
    const trackH = sb.clientHeight;
    const thumbH = Math.min(
      trackH,
      Math.max(36, Math.round((trackH * el.clientHeight) / el.scrollHeight))
    );
    const maxTop = trackH - thumbH;
    const top = maxTop <= 0 ? 0 : maxTop * (el.scrollTop / maxScroll);

    thumb.style.height = `${thumbH}px`;
    thumb.style.transform = `translateY(${top}px)`;
  }, []);

  const handleScroll = useCallback(() => {
    updateScrollbar();
    const atBottom = checkIfAtBottom();
    isAtBottomRef.current = atBottom;
    setShowJump(!atBottom);
  }, [checkIfAtBottom, updateScrollbar]);

  const scrollToBottom = useCallback((smooth = false) => {
    const el = logRef.current;
    if (!el) return;
    isAtBottomRef.current = true;
    setShowJump(false);
    if (smooth) {
      el.scrollTo({ top: el.scrollHeight, behavior: 'smooth' });
    } else {
      el.scrollTop = el.scrollHeight;
    }
  }, []);

  // When messages or streaming message updates, auto-scroll if user is at bottom
  useEffect(() => {
    if (isAtBottomRef.current) {
      scrollToBottom();
    }
    updateScrollbar();
  }, [messages, streamingMessage, scrollToBottom, updateScrollbar]);

  // Handle custom thumb dragging
  const handleThumbPointerDown = (e: React.PointerEvent<HTMLDivElement>) => {
    if (e.pointerType === 'mouse' && e.button !== 0) return;
    const thumb = thumbRef.current;
    const log = logRef.current;
    if (!thumb || !log) return;

    isDraggingRef.current = true;
    thumb.classList.add('drag');
    try {
      thumb.setPointerCapture(e.pointerId);
    } catch {
      // Ignore capture error
    }
    dragStartYRef.current = e.clientY;
    dragStartScrollRef.current = log.scrollTop;
    e.preventDefault();
  };

  const handleThumbPointerMove = (e: React.PointerEvent<HTMLDivElement>) => {
    if (!isDraggingRef.current) return;
    const log = logRef.current;
    const sb = scrollbarRef.current;
    const thumb = thumbRef.current;
    if (!log || !sb || !thumb) return;

    const maxScroll = log.scrollHeight - log.clientHeight;
    const trackH = sb.clientHeight;
    const thumbH = thumb.offsetHeight;
    const maxTop = trackH - thumbH;
    if (maxScroll <= 0 || maxTop <= 0) return;

    const delta = ((e.clientY - dragStartYRef.current) / maxTop) * maxScroll;
    log.scrollTop = Math.max(0, Math.min(maxScroll, dragStartScrollRef.current + delta));
    e.preventDefault();
  };

  const handleThumbPointerUp = (e: React.PointerEvent<HTMLDivElement>) => {
    if (!isDraggingRef.current) return;
    isDraggingRef.current = false;
    const thumb = thumbRef.current;
    if (thumb) {
      thumb.classList.remove('drag');
      try {
        thumb.releasePointerCapture(e.pointerId);
      } catch {
        // Ignore
      }
    }
    updateScrollbar();
  };

  const handleTrackPointerDown = (e: React.PointerEvent<HTMLDivElement>) => {
    if (e.target === thumbRef.current) return;
    if (e.pointerType === 'mouse' && e.button !== 0) return;
    const log = logRef.current;
    const sb = scrollbarRef.current;
    const thumb = thumbRef.current;
    if (!log || !sb || !thumb) return;

    const maxScroll = log.scrollHeight - log.clientHeight;
    const trackH = sb.clientHeight;
    const thumbH = thumb.offsetHeight;
    const maxTop = trackH - thumbH;
    if (maxScroll <= 0 || maxTop <= 0) return;

    const rect = sb.getBoundingClientRect();
    const y = e.clientY - rect.top - thumbH / 2;
    const ratio = Math.max(0, Math.min(1, y / maxTop));
    isAtBottomRef.current = ratio >= 0.98;
    log.scrollTo({ top: ratio * maxScroll, behavior: 'smooth' });
    e.preventDefault();
  };

  const showInitialChips = messages.length === 1 && messages[0].greet;

  return (
    <div className="cw-logwrap">
      <div
        className="cw-log"
        ref={logRef}
        role="log"
        aria-live="polite"
        aria-label="Conversation"
        tabIndex={0}
        onScroll={handleScroll}
      >
        {messages.map(m => (
          <div key={m.id} className={`cw-msg ${m.role}`}>
            <div className="cw-bub">
              {m.role === 'bot' ? (
                <>
                  <MarkdownRenderer content={m.text} />
                  <PaymentAction
                    paymentUrl={m.paymentUrl}
                    trackingStatus={m.paymentTrackingStatus}
                  />
                </>
              ) : (
                m.text
              )}
            </div>
            <div className="cw-meta">
              <span>{formatTime(m.t)}</span>
              {m.tag && <span className="cw-stopped">{m.tag}</span>}
            </div>
          </div>
        ))}

        {/* Live typing / streaming message bubble */}
        {streamingMessage && (
          <>
            {streamingMessage.text ? (
              <div className="cw-msg bot">
                <div className="cw-bub">
                  <MarkdownRenderer content={streamingMessage.text} />
                  <PaymentAction
                    paymentUrl={streamingMessage.paymentUrl}
                    trackingStatus={streamingMessage.paymentTrackingStatus}
                  />
                </div>
              </div>
            ) : (
              <div className="cw-dots">
                <span className="cw-sr">Assistant is typing</span>
                <i />
                <i />
                <i />
              </div>
            )}
          </>
        )}

        {/* Quick prompt chips on greeting */}
        {showInitialChips && !streamingMessage && (
          <QuickChips chips={chips} onSelect={onSelectChip} />
        )}
      </div>

      {/* Custom Draggable Scrollbar */}
      <div
        className={`cw-scroll ${isScrollbarActive ? 'on' : ''}`}
        ref={scrollbarRef}
        aria-hidden="true"
        onPointerDown={handleTrackPointerDown}
      >
        <div
          className="cw-thumb"
          ref={thumbRef}
          onPointerDown={handleThumbPointerDown}
          onPointerMove={handleThumbPointerMove}
          onPointerUp={handleThumbPointerUp}
          onPointerCancel={handleThumbPointerUp}
        />
      </div>

      {/* Jump to latest button */}
      {showJump && (
        <button
          className="cw-jump"
          type="button"
          onClick={() => {
            scrollToBottom(true);
            inputRef?.current?.focus();
          }}
        >
          ↓ Jump to latest
        </button>
      )}
    </div>
  );
};

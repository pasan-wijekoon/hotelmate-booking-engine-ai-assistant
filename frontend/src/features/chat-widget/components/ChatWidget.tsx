import React, { useState, useRef, useEffect, useCallback } from 'react';
import type { ChatMessage, ChatSession } from '../types/chat';
import { useChat } from '../hooks/useChat';
import { useAudio } from '../hooks/useAudio';
import { LaunchButton } from './LaunchButton';
import { ChatHeader } from './ChatHeader';
import { ChatMenu } from './ChatMenu';
import { SessionDrawer } from './SessionDrawer';
import { MessageList } from './MessageList';
import { MessageInput } from './MessageInput';
import { DeleteConfirmModal } from './DeleteConfirmModal';
import { EmailModal } from './EmailModal';
import { EmailCaptureModal } from './EmailCaptureModal';
import { DEFAULT_CONFIG } from '../types/chat';
import { loadChatEmail, saveChatEmail } from '../service/chatStorage';
import {
  DEFAULT_WIDGET_CONFIG,
  getPublicWidgetConfig,
} from '../../control-panel/service/widgetConfigService';
import type { WidgetConfig } from '../../control-panel/service/widgetConfigService';
import { generateTranscriptText, exportChatAsTxt, maskCardNumbers } from '../utils/formatters';
import '../../../styles/chat-widget.css';
import { submitSessionRating } from '../service/chatSessionSyncService';

type EmailPrompt =
  | { purpose: 'new-chat' }
  | { purpose: 'associate-session'; sessionId: string; switchAfterSave: boolean }
  | { purpose: 'change-session'; sessionId: string };

export const ChatWidget: React.FC = () => {
  const [widgetConfig, setWidgetConfig] = useState<WidgetConfig>(DEFAULT_WIDGET_CONFIG);
  const [configError, setConfigError] = useState('');
  const [isOpen, setIsOpen] = useState(false);
  const [isSessionsOpen, setIsSessionsOpen] = useState(false);
  const [isMenuOpen, setIsMenuOpen] = useState(false);
  const [isDeleteModalOpen, setIsDeleteModalOpen] = useState(false);
  const [isEmailModalOpen, setIsEmailModalOpen] = useState(false);
  const [emailPrompt, setEmailPrompt] = useState<EmailPrompt | null>(null);
  const [savedEmail, setSavedEmail] = useState(loadChatEmail);
  const [inputText, setInputText] = useState('');
  const [exportError, setExportError] = useState('');
  const [ratingOpen, setRatingOpen] = useState(false);
  const [rating, setRating] = useState(0);
  const [ratingComment, setRatingComment] = useState('');
  const [rated, setRated] = useState(false);
  const [ratedSessionId, setRatedSessionId] = useState<string | null>(null);
  const [ratingError, setRatingError] = useState('');

  const inputRef = useRef<HTMLTextAreaElement | null>(null);
  const panelRef = useRef<HTMLElement | null>(null);
  const resizePointerRef = useRef<{ pointerId: number; startX: number; startWidth: number } | null>(null);
  const [panelWidth, setPanelWidth] = useState<number | null>(null);

  const handleResizeStart = (event: React.PointerEvent<HTMLDivElement>) => {
    if (window.matchMedia('(max-width: 480px)').matches) return;
    event.preventDefault();
    event.currentTarget.setPointerCapture(event.pointerId);
    resizePointerRef.current = {
      pointerId: event.pointerId,
      startX: event.clientX,
      startWidth: panelRef.current?.getBoundingClientRect().width ?? 460,
    };
  };

  const handleResizeMove = (event: React.PointerEvent<HTMLDivElement>) => {
    const drag = resizePointerRef.current;
    if (!drag || drag.pointerId !== event.pointerId) return;
    const width = drag.startWidth - (event.clientX - drag.startX);
    setPanelWidth(Math.max(360, Math.min(width, window.innerWidth - 40)));
  };

  const handleResizeEnd = (event: React.PointerEvent<HTMLDivElement>) => {
    if (resizePointerRef.current?.pointerId === event.pointerId) {
      resizePointerRef.current = null;
    }
  };

  const { soundOn, toggleSound, initAudio, playPop } = useAudio();
  const chatConfig = React.useMemo(() => ({
    ...DEFAULT_CONFIG,
    greeting: widgetConfig.greeting,
    chips: widgetConfig.chips,
  }), [widgetConfig]);

  const {
    sessions,
    activeSessionId,
    messages,
    isBusy,
    streamingMessage,
    sendMessage,
    stopResponse,
    createNewChat,
    updateSessionEmail,
    switchSession,
    deleteSession,
    renameSession,
  } = useChat({
    config: chatConfig,
    onAssistantMessageFinished: playPop
  });
  const activeSession = sessions.find((s: ChatSession) => s.id === activeSessionId);

  const handleTranscriptEmailChange = useCallback(async (email: string) => {
    if (!activeSession) throw new Error('No active chat session.');
    await updateSessionEmail(activeSession.id, email);
    saveChatEmail(email);
    setSavedEmail(email);
  }, [activeSession, updateSessionEmail]);

  const handleChangeActiveEmail = useCallback(() => {
    if (activeSession) setEmailPrompt({ purpose: 'change-session', sessionId: activeSession.id });
  }, [activeSession]);

  const handleStartNewChat = useCallback(() => {
    if (savedEmail) void createNewChat(savedEmail);
    else setEmailPrompt({ purpose: 'new-chat' });
  }, [createNewChat, savedEmail]);

  const handleSelectSession = useCallback((sessionId: string) => {
    const target = sessions.find((s: ChatSession) => s.id === sessionId);
    if (target && !target.email) {
      setEmailPrompt({ purpose: 'associate-session', sessionId, switchAfterSave: true });
      return;
    }
    switchSession(sessionId);
  }, [sessions, switchSession]);

  const handleEmailPromptSubmit = useCallback(async (email: string) => {
    if (!emailPrompt) return;
    if (emailPrompt.purpose === 'new-chat') {
      await createNewChat(email);
    } else {
      await updateSessionEmail(emailPrompt.sessionId, email);
      if (emailPrompt.purpose === 'associate-session' && emailPrompt.switchAfterSave) {
        switchSession(emailPrompt.sessionId);
      }
    }
    saveChatEmail(email);
    setSavedEmail(email);
    setEmailPrompt(null);
  }, [createNewChat, emailPrompt, switchSession, updateSessionEmail]);

  useEffect(() => {
    if (!activeSession || activeSession.email || savedEmail || emailPrompt) return;
    if (activeSession.msgs.some(message => message.role === 'user')) return;
    setEmailPrompt({ purpose: 'associate-session', sessionId: activeSession.id, switchAfterSave: false });
  }, [activeSession, emailPrompt, savedEmail]);

  useEffect(() => {
    let isCurrent = true;
    setConfigError('');
    void getPublicWidgetConfig(DEFAULT_CONFIG.hotelId)
      .then(config => {
        if (isCurrent) setWidgetConfig(config);
      })
      .catch((error: unknown) => {
        if (isCurrent) {
          setConfigError(error instanceof Error ? error.message : 'Could not load widget configuration.');
        }
      });
    return () => { isCurrent = false; };
  }, []);

  const handleOpen = useCallback(() => {
    initAudio();
    setIsOpen(true);
    setTimeout(() => {
      inputRef.current?.focus({ preventScroll: true });
    }, 50);
  }, [initAudio]);

  const handleClose = useCallback(() => {
    setIsOpen(false);
    setIsSessionsOpen(false);
    setIsMenuOpen(false);
    setIsDeleteModalOpen(false);
  }, []);

  const handleSendMessage = useCallback(
    (text: string) => {
      const trimmed = text.trim();
      if (!trimmed || isBusy) return;
      if (!activeSession?.email) {
        if (activeSession) {
          setEmailPrompt({ purpose: 'associate-session', sessionId: activeSession.id, switchAfterSave: false });
        }
        return;
      }
      initAudio();
      setInputText('');
      void sendMessage(trimmed);
    },
    [activeSession, initAudio, isBusy, sendMessage]
  );

  const handleSelectChip = useCallback(
    (chip: string) => {
      handleSendMessage(chip);
    },
    [handleSendMessage]
  );

  // Keyboard accessibility: Escape handling
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && isOpen) {
        if (isDeleteModalOpen) {
          setIsDeleteModalOpen(false);
        } else if (isMenuOpen) {
          setIsMenuOpen(false);
        } else if (isSessionsOpen) {
          setIsSessionsOpen(false);
        } else {
          handleClose();
        }
      }
    };

    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [isOpen, isDeleteModalOpen, isMenuOpen, isSessionsOpen, handleClose]);

  const hasUserMessages = messages.some((m: ChatMessage) => m.role === 'user');

  const handleRatingSubmit = async () => {
    if (!activeSessionId || rating < 1 || ratedSessionId === activeSessionId) return;
    try { await submitSessionRating(chatConfig.hotelId, activeSessionId, rating, ratingComment); setRated(true); setRatedSessionId(activeSessionId); setRatingOpen(false); }
    catch (error) { setRatingError(error instanceof Error ? error.message : 'Could not submit rating.'); }
  };

  // Export chat as .txt
  const handleExportTxt = useCallback(async () => {
    const sessionTitle = activeSession?.title || 'Chat';
    const sanitizedTitle = maskCardNumbers(sessionTitle)
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, '-')
      .replace(/^-+|-+$/g, '') || 'chat';
    const dateStr = new Date().toISOString().slice(0, 10);
    const filename = `${sanitizedTitle}-${dateStr}.txt`;
    setExportError('');
    try {
      const textContent = generateTranscriptText(messages, sessionTitle);
      exportChatAsTxt(textContent, filename);
    } catch {
      setExportError('Unable to export the transcript.');
    }
  }, [messages, activeSession]);

  const handleDeleteCurrentChat = useCallback(() => {
    if (!activeSessionId) return;
    setIsDeleteModalOpen(true);
  }, [activeSessionId]);

  const handleConfirmDeleteCurrentChat = useCallback(() => {
    if (activeSessionId) {
      deleteSession(activeSessionId);
    }
  }, [activeSessionId, deleteSession]);

  return (
    <div
      className="cw"
      id="cw"
      style={{
        '--widget-left': widgetConfig.widget_position === 'left' ? '20px' : 'auto',
        '--widget-right': widgetConfig.widget_position === 'right' ? '20px' : 'auto',
        '--widget-position': widgetConfig.widget_position,
        '--brand-color': widgetConfig.brand_color,
        '--brand': widgetConfig.brand_color,
        '--text-color': widgetConfig.text_color,
        '--ink': widgetConfig.text_color,
        '--muted-text-color': widgetConfig.muted_text_color,
        '--muted': widgetConfig.muted_text_color,
        '--soft-surface-color': widgetConfig.soft_surface_color,
        '--mist': widgetConfig.soft_surface_color,
        '--border-color': widgetConfig.border_color,
        '--line': widgetConfig.border_color,
        '--link-color': widgetConfig.link_color,
        '--link': widgetConfig.link_color,
        '--surface-color': widgetConfig.surface_color,
        '--input-border-color': widgetConfig.input_border_color,
        '--placeholder-color': widgetConfig.placeholder_color,
        '--hover-surface-color': widgetConfig.hover_surface_color,
        '--selected-surface-color': widgetConfig.selected_surface_color,
        '--selected-border-color': widgetConfig.selected_border_color,
        '--scrollbar-color': widgetConfig.scrollbar_color,
        '--scrollbar-hover-color': widgetConfig.scrollbar_hover_color,
        '--scrollbar-active-color': widgetConfig.scrollbar_active_color,
        '--danger-color': widgetConfig.danger_color,
        '--danger-surface-color': widgetConfig.danger_surface_color,
        '--send-button-text-color': widgetConfig.send_button_text_color,
        '--send-button-hover-color': widgetConfig.send_button_hover_color,
        '--shadow-color': widgetConfig.shadow_color,
        '--overlay-color': widgetConfig.overlay_color,
      } as React.CSSProperties}
    >
      <LaunchButton
        isOpen={isOpen}
        logoUrl={widgetConfig.logo_url}
        hotelName={widgetConfig.hotel_name}
        style={widgetConfig.launcher_style}
        onOpen={handleOpen}
      />

      <section
        ref={panelRef}
        className={`cw-panel ${isOpen ? 'open' : ''}`}
        style={{
          ...(panelWidth ? { width: `min(${panelWidth}px, calc(100vw - 40px))` } : {}),
          '--panel-content-width': panelWidth ? `min(${panelWidth - 2}px, calc(100vw - 42px))` : '100%',
        } as React.CSSProperties}
        id="hmPanel"
        role="dialog"
        aria-label="HotelMate assistant chat"
        aria-hidden={!isOpen}
      >
        <div
          className="cw-resize-handle"
          role="separator"
          aria-label="Resize chat width"
          aria-orientation="vertical"
          data-tooltip="Drag to resize chat width"
          onPointerDown={handleResizeStart}
          onPointerMove={handleResizeMove}
          onPointerUp={handleResizeEnd}
          onPointerCancel={handleResizeEnd}
        >
          <span aria-hidden="true">⋮</span>
        </div>
        <ChatHeader
          hotelName={widgetConfig.hotel_name}
          logoUrl={widgetConfig.logo_url}
          isSessionsOpen={isSessionsOpen}
          isMenuOpen={isMenuOpen}
          onToggleSessions={() => {
            setIsSessionsOpen(prev => !prev);
            setIsMenuOpen(false);
          }}
          onToggleMenu={() => setIsMenuOpen(prev => !prev)}
          onClose={handleClose}
        />

        <ChatMenu
          isOpen={isMenuOpen}
          soundOn={soundOn}
          hasUserMessages={hasUserMessages}
          onClose={() => setIsMenuOpen(false)}
          onExportTxt={handleExportTxt}
          onEmailTranscript={() => setIsEmailModalOpen(true)}
          onChangeEmail={handleChangeActiveEmail}
          onToggleSound={toggleSound}
          onDeleteCurrentChat={handleDeleteCurrentChat}
          onRateChat={() => { setRatingError(''); setRatingComment(''); setRatingOpen(true); }}
        />
        {ratingOpen && <div className="cw-modal" onMouseDown={e => { if (e.target === e.currentTarget) setRatingOpen(false); }}><div className="cw-card cw-rating" role="dialog" aria-modal="true" aria-labelledby="cwRatingTitle"><h2 id="cwRatingTitle">Rate this chat</h2><p>How was your experience?</p><div className="cw-rating-stars" role="group" aria-label="Choose a rating from one to five stars">{[1,2,3,4,5].map(star => <button key={star} type="button" aria-label={`${star} star${star > 1 ? 's' : ''}`} aria-pressed={rating === star} onClick={() => setRating(star)}>{star <= rating ? '★' : '☆'}</button>)}</div><label className="cw-rating-comment-label" htmlFor="cwRatingComment">Additional comments (optional)</label><textarea id="cwRatingComment" className="cw-rating-comment" value={ratingComment} onChange={e => setRatingComment(e.target.value)} maxLength={2000} rows={4} placeholder="Tell us more about your experience" />{ratingError && <p className="cw-err" role="alert">{ratingError}</p>}<div className="cw-mact"><button type="button" onClick={() => setRatingOpen(false)}>Cancel</button><button type="button" className="cw-solid" disabled={!rating} onClick={() => void handleRatingSubmit()}>Submit rating</button></div></div></div>}
        {rated && ratedSessionId === activeSessionId && <span aria-live="polite">Thanks for rating this chat.</span>}
        {exportError && <p className="cw-err" role="alert">{exportError}</p>}
        {configError && <p className="cw-err" role="alert">{configError}</p>}

        <SessionDrawer
          isOpen={isSessionsOpen}
          sessions={sessions}
          activeSessionId={activeSessionId}
          onClose={() => setIsSessionsOpen(false)}
          onSelectSession={handleSelectSession}
          onNewChat={handleStartNewChat}
          onRenameSession={renameSession}
          onDeleteSession={deleteSession}
        />

        <MessageList
          messages={messages}
          streamingMessage={streamingMessage}
          chips={widgetConfig.chips}
          onSelectChip={handleSelectChip}
          inputRef={inputRef}
        />

        <MessageInput
          value={inputText}
          onChange={setInputText}
          onSubmit={handleSendMessage}
          onStop={stopResponse}
          isBusy={isBusy}
          inputRef={inputRef}
        />


        <p className="cw-foot">
          AI-generated answers may be wrong. Don't share passwords or full card numbers here.
        </p>

        <DeleteConfirmModal
          isOpen={isDeleteModalOpen}
          onClose={() => setIsDeleteModalOpen(false)}
          onConfirm={handleConfirmDeleteCurrentChat}
          sessionTitle={activeSession?.title}
        />
        {isEmailModalOpen && (
          <EmailModal
            isOpen={isEmailModalOpen}
            onClose={() => setIsEmailModalOpen(false)}
            messages={messages}
            sessionTitle={activeSession?.title}
            hotelName={widgetConfig.hotel_name}
            hotelId={chatConfig.hotelId}
            email={activeSession?.email || savedEmail}
            onSaveEmail={handleTranscriptEmailChange}
          />
        )}
        {emailPrompt && (
          <EmailCaptureModal
            isOpen
            savedEmail={savedEmail}
            initialEmail={emailPrompt.purpose === 'change-session' ? activeSession?.email || savedEmail : ''}
            forceEdit={emailPrompt.purpose === 'change-session'}
            canCancel={emailPrompt.purpose === 'change-session'}
            title={emailPrompt.purpose === 'change-session' ? 'Change chat email' : 'Continue with your email'}
            description={emailPrompt.purpose === 'change-session'
              ? 'Choose the email address associated with this chat.'
              : 'Enter an email address to continue with this chat.'}
            onSubmit={handleEmailPromptSubmit}
            onCancel={() => setEmailPrompt(null)}
          />
        )}
      </section>
    </div>
  );
};
export default ChatWidget;

import React, { useState, useRef, useEffect, useCallback } from 'react';
import { useChat } from '../hooks/useChat';
import { useAudio } from '../hooks/useAudio';
import { LaunchButton } from './LaunchButton';
import { ChatHeader } from './ChatHeader';
import { ChatMenu } from './ChatMenu';
import { SessionDrawer } from './SessionDrawer';
import { MessageList } from './MessageList';
import { MessageInput } from './MessageInput';
import { EmailModal } from './EmailModal';
import { DEFAULT_CONFIG } from '../types/chat';
import { formatTime, generateTranscriptText, exportChatAsTxt } from '../utils/formatters';
import '../../styles/chat-widget.css';

export const ChatWidget: React.FC = () => {
  const [isOpen, setIsOpen] = useState(false);
  const [isSessionsOpen, setIsSessionsOpen] = useState(false);
  const [isMenuOpen, setIsMenuOpen] = useState(false);
  const [isEmailModalOpen, setIsEmailModalOpen] = useState(false);
  const [inputText, setInputText] = useState('');

  const inputRef = useRef<HTMLTextAreaElement | null>(null);

  const { soundOn, toggleSound, initAudio, playPop } = useAudio();

  const {
    sessions,
    activeSessionId,
    messages,
    isBusy,
    streamingMessage,
    sendMessage,
    stopResponse,
    createNewChat,
    switchSession,
    deleteSession,
    renameSession
  } = useChat({
    config: DEFAULT_CONFIG,
    onAssistantMessageFinished: playPop
  });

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
    setIsEmailModalOpen(false);
  }, []);

  const handleSendMessage = useCallback(
    (text: string) => {
      initAudio();
      setInputText('');
      sendMessage(text);
    },
    [initAudio, sendMessage]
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
        if (isEmailModalOpen) {
          setIsEmailModalOpen(false);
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
  }, [isOpen, isEmailModalOpen, isMenuOpen, isSessionsOpen, handleClose]);

  const hasUserMessages = messages.some(m => m.role === 'user');

  const activeSession = sessions.find(s => s.id === activeSessionId);

  // Export chat as .txt
  const handleExportTxt = useCallback(() => {
    const sessionTitle = activeSession?.title || 'Chat';
    const textContent = generateTranscriptText(messages, sessionTitle);
    const sanitizedTitle = sessionTitle
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, '-')
      .replace(/^-+|-+$/g, '') || 'chat';
    const dateStr = new Date().toISOString().slice(0, 10);
    const filename = `hotelmate-${sanitizedTitle}-${dateStr}.txt`;
    exportChatAsTxt(textContent, filename);
  }, [messages, activeSession]);

  const transcriptText = messages
    .map(
      m =>
        `[${formatTime(m.t)}] ${m.role === 'user' ? 'You' : 'Assistant'}: ${m.text}`
    )
    .join('\n');

  return (
    <div className="cw" id="cw">
      <LaunchButton isOpen={isOpen} onOpen={handleOpen} />

      <section
        className={`cw-panel ${isOpen ? 'open' : ''}`}
        id="hmPanel"
        role="dialog"
        aria-label="HotelMate assistant chat"
        aria-hidden={!isOpen}
      >
        <ChatHeader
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
          onOpenEmailModal={() => setIsEmailModalOpen(true)}
          onExportTxt={handleExportTxt}
          onToggleSound={toggleSound}
        />

        <SessionDrawer
          isOpen={isSessionsOpen}
          sessions={sessions}
          activeSessionId={activeSessionId}
          onClose={() => setIsSessionsOpen(false)}
          onSelectSession={switchSession}
          onNewChat={createNewChat}
          onRenameSession={renameSession}
          onDeleteSession={deleteSession}
        />

        <MessageList
          messages={messages}
          streamingMessage={streamingMessage}
          chips={DEFAULT_CONFIG.chips}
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

        <EmailModal
          isOpen={isEmailModalOpen}
          onClose={() => setIsEmailModalOpen(false)}
          transcriptText={transcriptText}
        />
      </section>
    </div>
  );
};
export default ChatWidget;

import React, { useEffect, useRef } from 'react';

interface ChatMenuProps {
  isOpen: boolean;
  onClose: () => void;
  onExportTxt: () => void;
  onEmailTranscript: () => void;
  onChangeEmail: () => void;
  onToggleSound: () => void;
  onDeleteCurrentChat: () => void;
  onRateChat: () => void;
  soundOn: boolean;
  hasUserMessages: boolean;
}

export const ChatMenu: React.FC<ChatMenuProps> = ({
  isOpen,
  onClose,
  onExportTxt,
  onEmailTranscript,
  onChangeEmail,
  onToggleSound,
  onDeleteCurrentChat,
  onRateChat,
  soundOn,
  hasUserMessages
}) => {
  const menuRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!isOpen) return;

    const handlePointerDownOutside = (e: MouseEvent | TouchEvent) => {
      if (menuRef.current && !menuRef.current.contains(e.target as Node)) {
        onClose();
      }
    };

    // Use a small timeout or mousedown/pointerdown to prevent immediate closure on click
    const timer = setTimeout(() => {
      document.addEventListener('pointerdown', handlePointerDownOutside);
    }, 0);

    return () => {
      clearTimeout(timer);
      document.removeEventListener('pointerdown', handlePointerDownOutside);
    };
  }, [isOpen, onClose]);

  if (!isOpen) return null;

  return (
    <div className="cw-menu" ref={menuRef} role="menu">

      

      <button
        type="button"
        role="menuitem"
        onClick={() => {
          onToggleSound();
          onClose();
        }}
      >
        {soundOn ? 'Turn sound off' : 'Turn sound on'}
      </button>

      <button
        type="button" role="menuitem" disabled={!hasUserMessages}
        onClick={() => { onClose(); onRateChat(); }}
      >Rate this chat</button>

      <button
        type="button"
        role="menuitem"
        disabled={!hasUserMessages}
        title={hasUserMessages ? '' : 'Send a message first'}
        onClick={() => {
          onClose();
          onExportTxt();
        }}
      >
        Export chat
      </button>

      <button
        type="button"
        role="menuitem"
        disabled={!hasUserMessages}
        title={hasUserMessages ? '' : 'Send a message first'}
        onClick={() => {
          onClose();
          onEmailTranscript();
        }}
      >
        Email transcript
      </button>

      <button
        type="button"
        role="menuitem"
        onClick={() => {
          onClose();
          onChangeEmail();
        }}
      >
        Change email
      </button>

      <button
        type="button"
        role="menuitem"
        className="cw-menu-danger"
        onClick={() => {
          onClose();
          onDeleteCurrentChat();
        }}
      >
        Delete current chat
      </button>
    </div>
  );
};

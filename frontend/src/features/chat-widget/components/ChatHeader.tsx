import React from 'react';

interface ChatHeaderProps {
  hotelName: string;
  logoUrl: string;
  onToggleSessions: () => void;
  onToggleMenu: () => void;
  onClose: () => void;
  isSessionsOpen: boolean;
  isMenuOpen: boolean;
}

export const ChatHeader: React.FC<ChatHeaderProps> = ({
  hotelName,
  logoUrl,
  onToggleSessions,
  onToggleMenu,
  onClose,
  isSessionsOpen,
  isMenuOpen
}) => {
  return (
    <header className="cw-head">
      <img
        src={logoUrl }
        alt={hotelName ? `${hotelName} logo` : 'HotelMate icon'}
        onError={event => {
          event.currentTarget.onerror = null;
          event.currentTarget.src = '/favicon.png';
        }}
      />
      <div className="cw-title">
        <b>{hotelName }</b>
        <span>IBE AI assistant</span>
      </div>

      <button
        className="cw-ib"
        type="button"
        aria-label="Chats and new chat"
        title="Create new session"
        data-tooltip="Create new session"
        aria-expanded={isSessionsOpen}
        onClick={onToggleSessions}
      >
        <svg
          width="18"
          height="18"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="2"
          strokeLinecap="round"
        >
          <path d="M12 5v14M5 12h14" />
        </svg>
      </button>

      <button
        className="cw-ib"
        type="button"
        aria-label="More options"
        title="More options"
        data-tooltip="More options"
        aria-haspopup="menu"
        aria-expanded={isMenuOpen}
        onClick={e => {
          e.stopPropagation();
          onToggleMenu();
        }}
      >
        <svg width="18" height="18" viewBox="0 0 24 24" fill="currentColor">
          <circle cx="5" cy="12" r="2" />
          <circle cx="12" cy="12" r="2" />
          <circle cx="19" cy="12" r="2" />
        </svg>
      </button>

      <button
        className="cw-ib"
        type="button"
        aria-label="Close chat"
        data-tooltip="Close chat"
        onClick={onClose}
      >
        <svg
          width="18"
          height="18"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="2"
          strokeLinecap="round"
        >
          <path d="M6 6l12 12M18 6L6 18" />
        </svg>
      </button>
    </header>
  );
};

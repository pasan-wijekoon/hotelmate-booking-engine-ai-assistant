import React from 'react';

const FALLBACK_LOGO = '/HotelMate_AI_Assistant_Logo.png';

export interface ChatHeaderProps {
  hotelName?: string;
  logoUrl?: string;
  onToggleSessions: () => void;
  onToggleMenu: () => void;
  onClose: () => void;
  isSessionsOpen?: boolean;
  isMenuOpen?: boolean;

  /** Conditional flags — all default to true so existing usage keeps working */
  showLogo?: boolean;
  showSubtitle?: boolean;
  showSessionsButton?: boolean;
  showMenuButton?: boolean;
  showCloseButton?: boolean;

  /** Optional extras */
  subtitle?: string;
  isConnected?: boolean;
  disabled?: boolean;
}

export const ChatHeader: React.FC<ChatHeaderProps> = ({
  hotelName,
  logoUrl,
  onToggleSessions,
  onToggleMenu,
  onClose,
  isSessionsOpen = false,
  isMenuOpen = false,
  showLogo = true,
  showSubtitle = true,
  showSessionsButton = true,
  showMenuButton = true,
  showCloseButton = true,
  subtitle = 'IBE AI assistant',
  isConnected,
  disabled = false,
}) => {
  const hasTitle = Boolean(hotelName?.trim());
  const logoSrc = logoUrl?.trim() ? logoUrl : FALLBACK_LOGO;

  return (
    <header className="cw-head">
      {showLogo && (
        <img
          src={logoSrc}
          alt={hasTitle ? `${hotelName} logo` : 'HotelMate icon'}
          onError={event => {
            // Only fall back once, and only if we weren't already on the fallback
            const img = event.currentTarget;
            img.onerror = null;
            if (!img.src.endsWith(FALLBACK_LOGO)) {
              img.src = FALLBACK_LOGO;
            }
          }}
        />
      )}

      <div className="cw-title">
        {hasTitle ? <b>{hotelName}</b> : <b>HotelMate</b>}
        {showSubtitle && subtitle && <span>{subtitle}</span>}
        {typeof isConnected === 'boolean' && (
          <span
            className={`cw-status ${isConnected ? 'is-online' : 'is-offline'}`}
            aria-label={isConnected ? 'Connected' : 'Disconnected'}
          />
        )}
      </div>

      {showSessionsButton && (
        <button
          className={`cw-ib${isSessionsOpen ? ' is-active' : ''}`}
          type="button"
          aria-label="Chats and new chat"
          title="Create new session"
          data-tooltip="Create new session"
          aria-expanded={isSessionsOpen}
          onClick={onToggleSessions}
          disabled={disabled}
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
      )}

      {showMenuButton && (
        <button
          className={`cw-ib${isMenuOpen ? ' is-active' : ''}`}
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
          disabled={disabled}
        >
          <svg width="18" height="18" viewBox="0 0 24 24" fill="currentColor">
            <circle cx="5" cy="12" r="2" />
            <circle cx="12" cy="12" r="2" />
            <circle cx="19" cy="12" r="2" />
          </svg>
        </button>
      )}

      {showCloseButton && (
        <button
          className="cw-ib"
          type="button"
          aria-label="Close chat"
          data-tooltip="Close chat"
          onClick={onClose}
          disabled={disabled}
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
      )}
    </header>
  );
};
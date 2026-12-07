import React from 'react';

interface LaunchButtonProps {
  isOpen: boolean;
  logoUrl: string;
  hotelName: string;
  style: 'icon' | 'icon_text';
  onOpen: () => void;
}

export const LaunchButton: React.FC<LaunchButtonProps> = ({ isOpen, logoUrl, hotelName, style, onOpen }) => {
  if (isOpen) return null;

  return (
    <button
      className={`cw-launch${style === 'icon_text' ? ' cw-launch--with-text' : ''}`}
      id="hmLaunch"
      type="button"
      aria-label={hotelName.trim() ? `Chat with ${hotelName}` : 'Ask HotelMate'}
      aria-controls="hmPanel"
      onClick={onOpen}
    >
      <img
        src={logoUrl || '/HotelMate_AI_Assistant_Logo.png'}
        alt="HotelMate icon"
        onError={event => {
          event.currentTarget.onerror = null;
          event.currentTarget.src = '/HotelMate_AI_Assistant_Logo.png';
        }}
      />
      {style === 'icon_text' && <span>{hotelName.trim() || 'Chat with us'}</span>}
    </button>
  );
};

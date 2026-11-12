import React from 'react';

interface LaunchButtonProps {
  isOpen: boolean;
  logoUrl: string;
  onOpen: () => void;
}

export const LaunchButton: React.FC<LaunchButtonProps> = ({ isOpen, logoUrl, onOpen }) => {
  if (isOpen) return null;

  return (
    <button
      className="cw-launch"
      id="hmLaunch"
      type="button"
      aria-label="Ask HotelMate"
      aria-controls="hmPanel"
      onClick={onOpen}
    >
      <img
        src={logoUrl || '/favicon.png'}
        alt="HotelMate icon"
        onError={event => {
          event.currentTarget.onerror = null;
          event.currentTarget.src = '/favicon.png';
        }}
      />
    </button>
  );
};

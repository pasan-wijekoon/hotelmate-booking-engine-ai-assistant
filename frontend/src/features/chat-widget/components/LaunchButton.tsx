import React from 'react';

interface LaunchButtonProps {
  isOpen: boolean;
  onOpen: () => void;
}

export const LaunchButton: React.FC<LaunchButtonProps> = ({ isOpen, onOpen }) => {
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
      <img src="./favicon.png" alt="HotelMate icon" />
    </button>
  );
};

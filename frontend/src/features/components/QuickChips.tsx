import React from 'react';

interface QuickChipsProps {
  chips: string[];
  onSelect: (chip: string) => void;
}

export const QuickChips: React.FC<QuickChipsProps> = ({ chips, onSelect }) => {
  return (
    <div className="cw-chips">
      {chips.map(chip => (
        <button
          key={chip}
          className="cw-chip"
          type="button"
          onClick={() => onSelect(chip)}
        >
          {chip}
        </button>
      ))}
    </div>
  );
};

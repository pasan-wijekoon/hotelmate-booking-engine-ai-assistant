import React from 'react';

interface DeleteConfirmModalProps {
  isOpen: boolean;
  onClose: () => void;
  onConfirm: () => void;
  sessionTitle?: string;
}

export const DeleteConfirmModal: React.FC<DeleteConfirmModalProps> = ({
  isOpen,
  onClose,
  onConfirm,
  sessionTitle
}) => {
  if (!isOpen) return null;

  return (
    <div
      className="cw-modal"
      onMouseDown={e => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div
        className="cw-card"
        role="dialog"
        aria-modal="true"
        aria-labelledby="cwDeleteModalTitle"
      >
        <h2 id="cwDeleteModalTitle">Delete current chat?</h2>
        <p>
          {sessionTitle
            ? `Are you sure you want to delete "${sessionTitle}"? This action cannot be undone.`
            : 'Are you sure you want to delete this chat session? This action cannot be undone.'}
        </p>

        <div className="cw-mact">
          <button type="button" onClick={onClose}>
            Cancel
          </button>
          <button
            type="button"
            className="cw-solid cw-btn-danger"
            onClick={() => {
              onConfirm();
              onClose();
            }}
          >
            Delete
          </button>
        </div>
      </div>
    </div>
  );
};

import React, { useState } from 'react';
import type { ChatSession } from '../types/chat';
import { formatRelativeDate } from '../utils/formatters';

interface SessionDrawerProps {
  isOpen: boolean;
  sessions: ChatSession[];
  activeSessionId: string;
  onSelectSession: (id: string) => void;
  onNewChat: () => void;
  onRenameSession: (id: string, name: string) => void;
  onDeleteSession: (id: string) => void;
  onClose: () => void;
}

export const SessionDrawer: React.FC<SessionDrawerProps> = ({
  isOpen,
  sessions,
  activeSessionId,
  onSelectSession,
  onNewChat,
  onRenameSession,
  onDeleteSession,
  onClose
}) => {
  const [renamingId, setRenamingId] = useState<string | null>(null);
  const [renameValue, setRenameValue] = useState<string>('');
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);

  if (!isOpen) return null;

  const handleStartRename = (s: ChatSession) => {
    setRenamingId(s.id);
    setRenameValue(s.title);
    setConfirmDeleteId(null);
  };

  const handleSaveRename = (id: string) => {
    onRenameSession(id, renameValue);
    setRenamingId(null);
  };

  const sortedSessions = [...sessions].sort((a, b) => b.updated - a.updated);

  return (
    <div className="cw-sessions">
      <div className="cw-shead">
        <b>Your chats</b>
        <button
          type="button"
          className="cw-newbtn"
          onClick={() => {
            onNewChat();
            onClose();
          }}
        >
          New chat
        </button>
      </div>

      <div className="cw-slist">
        {sortedSessions.map(session => {
          const isActive = session.id === activeSessionId;
          const msgCount = session.msgs.filter(m => !m.greet).length;
          const msgLabel = `${msgCount} ${msgCount === 1 ? 'message' : 'messages'}, ${formatRelativeDate(session.updated)}`;

          if (renamingId === session.id) {
            return (
              <div key={session.id} className={`cw-sess ${isActive ? 'on' : ''}`}>
                <input
                  className="cw-rename"
                  value={renameValue}
                  maxLength={60}
                  aria-label="Chat name"
                  autoFocus
                  onChange={e => setRenameValue(e.target.value)}
                  onKeyDown={e => {
                    if (e.key === 'Escape') {
                      e.stopPropagation();
                      setRenamingId(null);
                    } else if (e.key === 'Enter') {
                      e.preventDefault();
                      handleSaveRename(session.id);
                    }
                  }}
                />
                <div className="cw-sact">
                  <button type="button" onClick={() => handleSaveRename(session.id)}>
                    Save
                  </button>
                  <button type="button" onClick={() => setRenamingId(null)}>
                    Cancel
                  </button>
                </div>
              </div>
            );
          }

          return (
            <div key={session.id} className={`cw-sess ${isActive ? 'on' : ''}`}>
              <button
                type="button"
                className="cw-sopen"
                onClick={() => {
                  onSelectSession(session.id);
                  onClose();
                }}
              >
                <b>{session.title}</b>
                <span>{msgLabel}</span>
              </button>

              <div className="cw-sact">
                {confirmDeleteId === session.id ? (
                  <>
                    <span>Delete chat?</span>
                    <button
                      type="button"
                      onClick={() => {
                        onDeleteSession(session.id);
                        setConfirmDeleteId(null);
                      }}
                    >
                      Delete
                    </button>
                    <button type="button" onClick={() => setConfirmDeleteId(null)}>
                      Cancel
                    </button>
                  </>
                ) : (
                  <>
                    <button type="button" onClick={() => handleStartRename(session)}>
                      Rename
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        setConfirmDeleteId(session.id);
                        setRenamingId(null);
                      }}
                    >
                      Delete
                    </button>
                  </>
                )}
              </div>
            </div>
          );
        })}
      </div>

      <button type="button" className="cw-back" onClick={onClose}>
        Back to chat
      </button>
    </div>
  );
};

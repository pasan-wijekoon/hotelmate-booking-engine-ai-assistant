import { useEffect, useRef, useState } from 'react';
import { useHotelContext } from '../context/HotelContext';
import {
  fetchHotelChatSessions,
} from '../../chat-widget/service/chatSessionSyncService';
import type { RemoteSession } from '../../chat-widget/service/chatSessionSyncService';

export function ChatSessionsPage() {
  const { selectedHotel } = useHotelContext();
  const [sessions, setSessions] = useState<RemoteSession[]>([]);
  const [activeSessionId, setActiveSessionId] = useState<string | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string>('');
  const dialogRef = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    if (!selectedHotel?.hotelID) {
      setLoading(false);
      setSessions([]);
      setActiveSessionId(null);
      return;
    }

    setLoading(true);
    setError('');

    fetchHotelChatSessions(selectedHotel.hotelID)
      .then((data) => {
        setSessions(data);
        setActiveSessionId(null);
      })
      .catch((err: unknown) => {
        setError(err instanceof Error ? err.message : 'Could not fetch chat sessions.');
      })
      .finally(() => {
        setLoading(false);
      });
  }, [selectedHotel?.hotelID]);

  const activeSession = sessions.find((session) => session.session_id === activeSessionId) || null;

  useEffect(() => {
    const dialog = dialogRef.current;
    if (activeSession && dialog && !dialog.open) {
      dialog.showModal();
    }
  }, [activeSession]);

  function closeTranscript() {
    if (dialogRef.current?.open) {
      dialogRef.current.close();
    }
    setActiveSessionId(null);
  }

  return (
    <>
      <p className="eyebrow">CHAT SESSIONS</p>
      <h1>Chat Sessions</h1>
      <p>
        View real-time guest conversations, inquiry history, and interactions synchronized with the database for{' '}
        <strong>{selectedHotel?.hotelName || 'your property'}</strong>.
      </p>

      {error && <div className="login-error-banner" style={{ margin: '16px 0' }}>{error}</div>}

      {loading ? (
        <div className="dashboard-placeholder">
          <p>Loading synchronized sessions from database...</p>
        </div>
      ) : sessions.length === 0 ? (
        <div className="dashboard-placeholder">
          <div className="dashboard-placeholder-icon" aria-hidden="true">💬</div>
          <h2>No chat sessions found</h2>
          <p>Conversations started in the guest chat widget will appear here automatically.</p>
        </div>
      ) : (
        <div
          style={{
            marginTop: '24px',
            overflowX: 'auto',
            background: '#fff',
            border: '1px solid #d8e2e8',
            borderRadius: '12px',
          }}
        >
          <table style={{ width: '100%', borderCollapse: 'collapse', textAlign: 'left' }}>
            <caption
              style={{
                padding: '16px 20px',
                textAlign: 'left',
                fontSize: '15px',
                fontWeight: 600,
                color: '#566b78',
              }}
            >
              Conversations ({sessions.length})
            </caption>
            <thead>
              <tr style={{ background: '#f7fafb', color: '#566b78', fontSize: '12px' }}>
                {['Session ID', 'Started', 'Messages', 'Last message'].map((heading) => (
                  <th
                    key={heading}
                    scope="col"
                    style={{
                      padding: '12px 20px',
                      borderTop: '1px solid #eef3f6',
                      borderBottom: '1px solid #eef3f6',
                      fontWeight: 600,
                      whiteSpace: 'nowrap',
                    }}
                  >
                    {heading}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {sessions.map((session) => {
                const messageCount = session.messages?.length ?? 0;
                const lastMessage = session.messages?.[messageCount - 1]?.content || 'Empty conversation';

                return (
                  <tr
                    key={session.session_id}
                    onClick={() => setActiveSessionId(session.session_id)}
                    style={{ cursor: 'pointer', color: '#0d2b3b', fontSize: '13px' }}
                  >
                    <td style={{ padding: '14px 20px', borderBottom: '1px solid #eef3f6' }}>
                      <button
                        type="button"
                        onClick={() => setActiveSessionId(session.session_id)}
                        title={session.session_id}
                        style={{
                          border: 0,
                          padding: 0,
                          background: 'none',
                          color: '#1a73e8',
                          font: 'inherit',
                          textAlign: 'left',
                          cursor: 'pointer',
                        }}
                      >
                        {session.session_id}
                      </button>
                    </td>
                    <td style={{ padding: '14px 20px', borderBottom: '1px solid #eef3f6', whiteSpace: 'nowrap' }}>
                      {session.started_at ? new Date(session.started_at).toLocaleString() : 'Recent'}
                    </td>
                    <td style={{ padding: '14px 20px', borderBottom: '1px solid #eef3f6', whiteSpace: 'nowrap' }}>
                      {messageCount}
                    </td>
                    <td
                      title={lastMessage}
                      style={{
                        padding: '14px 20px',
                        borderBottom: '1px solid #eef3f6',
                        maxWidth: '360px',
                        overflow: 'hidden',
                        textOverflow: 'ellipsis',
                        whiteSpace: 'nowrap',
                      }}
                    >
                      {lastMessage}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      {activeSession && (
        <dialog
          ref={dialogRef}
          aria-labelledby="chat-session-dialog-title"
          onClose={() => setActiveSessionId(null)}
          onClick={(event) => {
            if (event.target === event.currentTarget) {
              closeTranscript();
            }
          }}
          style={{
            width: 'min(760px, calc(100vw - 32px))',
            maxHeight: 'calc(100vh - 40px)',
            padding: 0,
            border: '1px solid #d8e2e8',
            borderRadius: '12px',
            color: '#0d2b3b',
          }}
        >
          <div style={{ display: 'flex', flexDirection: 'column', maxHeight: 'calc(100vh - 42px)' }}>
            <header
              style={{
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'space-between',
                gap: '16px',
                padding: '20px',
                borderBottom: '1px solid #eef3f6',
              }}
            >
              <div style={{ minWidth: 0 }}>
                <h2
                  id="chat-session-dialog-title"
                  style={{ margin: 0, fontSize: '16px', overflowWrap: 'anywhere' }}
                >
                  Session: {activeSession.session_id}
                </h2>
                <span style={{ fontSize: '12px', color: '#62727a' }}>
                  Started: {new Date(activeSession.started_at).toLocaleString()}
                  {' · '}
                  {activeSession.messages.length} messages
                </span>
              </div>
              <button
                type="button"
                onClick={closeTranscript}
                aria-label="Close conversation"
                style={{
                  border: '1px solid #d8e2e8',
                  borderRadius: '8px',
                  padding: '8px 12px',
                  background: '#fff',
                  color: '#0d2b3b',
                  cursor: 'pointer',
                  whiteSpace: 'nowrap',
                }}
              >
                Close
              </button>
            </header>

            <div
              style={{
                minHeight: '160px',
                overflowY: 'auto',
                display: 'flex',
                flexDirection: 'column',
                gap: '12px',
                padding: '20px',
              }}
            >
              {activeSession.messages.map((message, index) => {
                const isGuest = message.role === 'guest';
                return (
                  <div
                    key={`${message.created_at}-${index}`}
                    style={{
                      alignSelf: isGuest ? 'flex-end' : 'flex-start',
                      maxWidth: '75%',
                      background: isGuest ? '#1a73e8' : '#eef3f6',
                      color: isGuest ? '#fff' : '#0d2b3b',
                      padding: '10px 14px',
                      borderRadius: '14px',
                      fontSize: '13px',
                      lineHeight: '1.4',
                      overflowWrap: 'anywhere',
                    }}
                  >
                    <div
                      style={{
                        fontSize: '10px',
                        fontWeight: 700,
                        marginBottom: '4px',
                        opacity: 0.8,
                        textTransform: 'uppercase',
                      }}
                    >
                      {isGuest ? 'Guest' : 'Assistant'}
                    </div>
                    <div>{message.content}</div>
                  </div>
                );
              })}
            </div>
          </div>
        </dialog>
      )}
    </>
  );
}

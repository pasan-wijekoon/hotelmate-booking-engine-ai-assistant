import { useEffect, useRef, useState } from 'react';
import { getDefaultAgents } from '../service/agentService';
import type { Agent } from '../service/agentService';
import { getControlPanelTokens } from '../utils/session';

export function DefaultAgentsPage() {
  const [agents, setAgents] = useState<Agent[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [errorMessage, setErrorMessage] = useState('');
  const [searchQuery, setSearchQuery] = useState('');
  const [selectedAgent, setSelectedAgent] = useState<Agent | null>(null);

  const detailDialogRef = useRef<HTMLDialogElement>(null);
  const accessToken = getControlPanelTokens()?.accessToken;

  useEffect(() => {
    let isCurrent = true;
    if (!accessToken) {
      setIsLoading(false);
      setErrorMessage('Sign in again to view default agents.');
      return;
    }

    setIsLoading(true);
    setErrorMessage('');

    getDefaultAgents(accessToken)
      .then((data) => {
        if (isCurrent) {
          setAgents(data);
          setIsLoading(false);
        }
      })
      .catch((error: unknown) => {
        if (isCurrent) {
          setErrorMessage(error instanceof Error ? error.message : 'Could not load default agents.');
          setIsLoading(false);
        }
      });

    return () => {
      isCurrent = false;
    };
  }, [accessToken]);

  function handleOpenDetails(agent: Agent) {
    setSelectedAgent(agent);
    detailDialogRef.current?.showModal();
  }

  function handleCloseDetails() {
    detailDialogRef.current?.close();
    setSelectedAgent(null);
  }

  const filteredAgents = agents.filter((agent) => {
    const q = searchQuery.toLowerCase().trim();
    if (!q) return true;
    const nameMatch = agent.name.toLowerCase().includes(q);
    const descMatch = agent.description.toLowerCase().includes(q);
    const toolMatch = agent.tools?.some(
      (t) => t.tool_name.toLowerCase().includes(q) || t.tool_description.toLowerCase().includes(q)
    );
    return nameMatch || descMatch || toolMatch;
  });

  return (
    <>
      <p className="eyebrow">SYSTEM AGENTS</p>
      <h1>Default Agents</h1>
      <p>
        Default agents are system-managed worker agents fetched from the database.
        These agents are release-managed and read-only.
      </p>

      

      {isLoading && <p role="status">Loading default agents…</p>}
      {errorMessage && <p role="alert" className="login-error">{errorMessage}</p>}

      {!isLoading && !errorMessage && (
        <>
          <div className="agents-toolbar">
            <input
              type="search"
              className="wc-input agents-search-input"
              placeholder="Search agents or tools…"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              aria-label="Search agents or tools"
            />
            <span style={{ fontSize: '13px', color: '#64748b' }}>
              Showing {filteredAgents.length} of {agents.length} agents
            </span>
          </div>

          <div className="agents-table-container">
            <table className="agents-table">
              <thead>
                <tr>
                  <th scope="col" style={{ width: '22%' }}>Agent Name</th>
                  <th scope="col" style={{ width: '38%' }}>Description</th>
                  <th scope="col" style={{ width: '24%' }}>Tools</th>
                  <th scope="col" style={{ width: '8%' }}>Status</th>
                  <th scope="col" style={{ width: '8%' }}>Actions</th>
                </tr>
              </thead>
              <tbody>
                {filteredAgents.length === 0 ? (
                  <tr>
                    <td colSpan={5} style={{ textAlign: 'center', padding: '32px', color: '#64748b' }}>
                      No agents match your search criteria.
                    </td>
                  </tr>
                ) : (
                  filteredAgents.map((agent) => (
                    <tr key={agent.id || agent.name}>
                      <td>
                        <div className="agent-name-cell">
                          <span className="agent-name-title">{agent.name}</span>
                          <span
                            className={`badge-pill ${
                              agent.agent_type === 'supervisor' ? 'badge-supervisor' : 'badge-default'
                            }`}
                          >
                            {agent.agent_type === 'supervisor' ? 'Supervisor' : 'Default Worker'}
                          </span>
                        </div>
                      </td>
                      <td>
                        <div style={{ lineHeight: '1.5', color: '#334155' }}>
                          {agent.description}
                        </div>
                      </td>
                      <td>
                        <div className="tools-pill-list">
                          {agent.tools && agent.tools.length > 0 ? (
                            agent.tools.map((tool) => (
                              <span
                                key={tool.tool_name}
                                className="tool-pill"
                                title={`${tool.tool_name}: ${tool.tool_description}`}
                              >
                                {tool.tool_name}
                              </span>
                            ))
                          ) : (
                            <span style={{ fontSize: '12px', color: '#94a3b8' }}>None</span>
                          )}
                        </div>
                      </td>
                      <td>
                        <span className={`badge-pill badge-status-${agent.status || 'live'}`}>
                          {agent.status ? agent.status.toUpperCase() : 'LIVE'}
                        </span>
                      </td>
                      <td className="agent-actions-cell">
                        <button
                          type="button"
                          className="agent-view-btn"
                          onClick={() => handleOpenDetails(agent)}
                        >
                          View Details
                        </button>
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </>
      )}

      {/* Agent Detail Modal */}
      <dialog
        ref={detailDialogRef}
        className="agent-detail-dialog"
        aria-labelledby="agent-detail-title"
      >
        {selectedAgent && (
          <>
            <div className="agent-modal-header">
              <div>
                <h2 id="agent-detail-title">{selectedAgent.name}</h2>
                <div style={{ display: 'flex', gap: '8px', marginTop: '6px' }}>
                  <span
                    className={`badge-pill ${
                      selectedAgent.agent_type === 'supervisor' ? 'badge-supervisor' : 'badge-default'
                    }`}
                  >
                    {selectedAgent.agent_type === 'supervisor' ? 'Supervisor Agent' : 'Default Worker Agent'}
                  </span>
                  <span className={`badge-pill badge-status-${selectedAgent.status || 'live'}`}>
                    {selectedAgent.status ? selectedAgent.status.toUpperCase() : 'LIVE'}
                  </span>
                </div>
              </div>
              <button
                type="button"
                className="wc-btn-secondary"
                style={{ padding: '6px 12px', fontSize: '12px' }}
                onClick={handleCloseDetails}
              >
                ✕ Close
              </button>
            </div>

            <div className="agent-modal-body">
              <div>
                <h3 className="agent-modal-section-title">Description</h3>
                <p className="agent-modal-text">{selectedAgent.description}</p>
              </div>

              <div>
                <h3 className="agent-modal-section-title">Instructions Summary</h3>
                <p className="agent-modal-text" style={{ whiteSpace: 'pre-line' }}>
                  {selectedAgent.instructions}
                </p>
              </div>

              <div>
                <h3 className="agent-modal-section-title">
                  Assigned Tools ({selectedAgent.tools?.length || 0})
                </h3>
                {selectedAgent.tools && selectedAgent.tools.length > 0 ? (
                  selectedAgent.tools.map((tool) => (
                    <div className="agent-tool-card" key={tool.tool_name}>
                      <div className="agent-tool-card-header">
                        <span className="agent-tool-name">{tool.tool_name}</span>
                        <span className="badge-pill badge-status-live">
                          {tool.approval_status ? tool.approval_status.toUpperCase() : 'APPROVED'}
                        </span>
                      </div>
                      <p style={{ margin: '4px 0 6px', fontSize: '13px', color: '#475569' }}>
                        {tool.tool_description}
                      </p>
                      <div style={{ fontSize: '11px', color: '#94a3b8', fontFamily: 'monospace' }}>
                        Location: {tool.function_location}
                      </div>
                    </div>
                  ))
                ) : (
                  <p style={{ fontSize: '13px', color: '#64748b' }}>No tools assigned to this agent.</p>
                )}
              </div>
            </div>

            <div className="agent-modal-footer">
              <button
                type="button"
                className="wc-btn-primary"
                onClick={handleCloseDetails}
              >
                Done
              </button>
            </div>
          </>
        )}
      </dialog>
    </>
  );
}

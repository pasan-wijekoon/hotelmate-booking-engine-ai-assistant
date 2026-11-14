import { useEffect, useRef, useState } from 'react';
import { createSpecializedAgent, deleteSpecializedAgent, getSpecializedAgents, updateSpecializedAgent } from '../service/agentService';
import type { Agent, NewAgentTool } from '../service/agentService';
import { getControlPanelTokens } from '../utils/session';
import { useHotelContext } from '../context/HotelContext';

export function SpecializedAgentsPage() {
  const [agents, setAgents] = useState<Agent[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [errorMessage, setErrorMessage] = useState('');
  const [searchQuery, setSearchQuery] = useState('');
  const [selectedAgent, setSelectedAgent] = useState<Agent | null>(null);
  const [createOpen, setCreateOpen] = useState(false);
  const [toolOpen, setToolOpen] = useState(false);
  const [saving, setSaving] = useState(false);
  const [formError, setFormError] = useState('');
  const [newName, setNewName] = useState('');
  const [newDescription, setNewDescription] = useState('');
  const [newInstructions, setNewInstructions] = useState('');
  const [newTools, setNewTools] = useState<NewAgentTool[]>([]);
  const [toolName, setToolName] = useState('');
  const [toolDescription, setToolDescription] = useState('');
  const [toolFile, setToolFile] = useState<File | null>(null);
  const [editMode, setEditMode] = useState(false);

  const detailDialogRef = useRef<HTMLDialogElement>(null);
  const toolDialogRef = useRef<HTMLDialogElement>(null);
  const accessToken = getControlPanelTokens()?.accessToken;
  const { selectedHotel, isLoading: isHotelLoading } = useHotelContext();

  useEffect(() => {
    const dialog = toolDialogRef.current;
    if (!dialog) return;
    if (toolOpen && !dialog.open) dialog.showModal();
    if (!toolOpen && dialog.open) dialog.close();
  }, [toolOpen]);

  useEffect(() => {
    let isCurrent = true;

    if (!accessToken) {
      setIsLoading(false);
      setErrorMessage('Sign in again to view specialized agents.');
      return;
    }

    if (isHotelLoading) {
      return;
    }

    if (!selectedHotel?.hotelID) {
      setIsLoading(false);
      setAgents([]);
      setErrorMessage('');
      return;
    }

    setIsLoading(true);
    setErrorMessage('');

    getSpecializedAgents(accessToken, selectedHotel.hotelID)
      .then((data) => {
        if (isCurrent) {
          setAgents(data);
          setIsLoading(false);
        }
      })
      .catch((error: unknown) => {
        if (isCurrent) {
          setErrorMessage(
            error instanceof Error ? error.message : 'Could not load specialized agents.'
          );
          setIsLoading(false);
        }
      });

    return () => {
      isCurrent = false;
    };
  }, [accessToken, selectedHotel?.hotelID, isHotelLoading]);

  function handleOpenDetails(agent: Agent) {
    setSelectedAgent(agent);
    detailDialogRef.current?.showModal();
  }

  function handleCloseDetails() {
    detailDialogRef.current?.close();
    setSelectedAgent(null);
  }

  async function addTool() {
    if (!toolFile || !toolName.trim() || !toolDescription.trim()) return;
    if (!toolFile.name.toLowerCase().endsWith('.py')) {
      setFormError('Choose a Python (.py) file.');
      return;
    }
    if (toolFile.size > 1024 * 1024) {
      setFormError('Python files must be 1 MB or smaller.');
      return;
    }
    const code_snippet = await toolFile.text();
    if (!code_snippet.trim()) {
      setFormError('The Python file is empty.');
      return;
    }
    setNewTools((items) => [...items, {
      tool_name: toolName.trim(), tool_description: toolDescription.trim(),
      file_name: toolFile.name, code_snippet,
    }]);
    setToolName(''); setToolDescription(''); setToolFile(null); setFormError(''); setToolOpen(false);
  }

  async function saveAgent(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!accessToken || !selectedHotel?.hotelID) return;
    setSaving(true); setFormError('');
    try {
      const created = await createSpecializedAgent(accessToken, {
        hotel_id: selectedHotel.hotelID, name: newName.trim(), description: newDescription.trim(),
        instructions: newInstructions.trim(), tools: newTools,
      });
      setAgents((items) => [...items, created].sort((a, b) => a.name.localeCompare(b.name)));
      setCreateOpen(false); setNewName(''); setNewDescription(''); setNewInstructions(''); setNewTools([]);
    } catch (error) {
      setFormError(error instanceof Error ? error.message : 'Could not create agent.');
    } finally { setSaving(false); }
  }

  async function deleteAgent(agent: Agent) {
    if (!accessToken || !agent.id || !window.confirm(`Delete ${agent.name}? This cannot be undone.`)) return;
    try {
      await deleteSpecializedAgent(accessToken, agent.id);
      setAgents(items => items.filter(item => item.id !== agent.id));
      if (selectedAgent?.id === agent.id) handleCloseDetails();
    } catch (error) {
      setErrorMessage(error instanceof Error ? error.message : 'Could not delete agent.');
    }
  }

  async function addToolToSelected() {
    if (!toolFile || !toolName.trim() || !toolDescription.trim() || !selectedAgent) return;
    if (!toolFile.name.toLowerCase().endsWith('.py') || toolFile.size > 1024 * 1024) { setFormError('Choose a Python (.py) file no larger than 1 MB.'); return; }
    const code_snippet = await toolFile.text();
    if (!code_snippet.trim()) { setFormError('The Python file is empty.'); return; }
    const updated = {...selectedAgent, tools: [...(selectedAgent.tools || []), {tool_name:toolName.trim(), tool_description:toolDescription.trim(), function_location:toolFile.name, code_snippet, approval_status:'draft' as const}]};
    setSelectedAgent(updated); setToolName(''); setToolDescription(''); setToolFile(null); setToolOpen(false); setFormError(''); setEditMode(true);
  }

  const filteredAgents = agents.filter((agent) => {
    const q = searchQuery.toLowerCase().trim();
    if (!q) return true;
    const nameMatch = agent.name.toLowerCase().includes(q);
    const descMatch = agent.description.toLowerCase().includes(q);
    const toolMatch = agent.tools?.some(
      (t) =>
        t.tool_name.toLowerCase().includes(q) ||
        t.tool_description.toLowerCase().includes(q)
    );
    return nameMatch || descMatch || toolMatch;
  });

  return (
    <>
      
      <div className="specialized-title-row"><h1>Specialized Agents</h1>
        {selectedHotel && <button type="button" className="wc-btn-primary" onClick={() => { setFormError(''); setCreateOpen(true); }}>Create Agent</button>}
      </div>
     

      {!isHotelLoading && !selectedHotel && (
        <div className="dashboard-placeholder" style={{ marginTop: '24px' }}>
          <div className="dashboard-placeholder-icon" aria-hidden="true">🏨</div>
          <h2>Select a property</h2>
          <p>Please select a hotel property from the top switcher to view its specialized agents.</p>
        </div>
      )}

      {(isLoading || isHotelLoading) && selectedHotel && (
        <p role="status">Loading specialized agents…</p>
      )}

      {errorMessage && (
        <p role="alert" className="login-error">
          {errorMessage}
        </p>
      )}

      {!isLoading && !isHotelLoading && !errorMessage && selectedHotel && (
        <>
          <div className="agents-toolbar">
            <input
              type="search"
              className="wc-input agents-search-input"
              placeholder="Search specialized agents or tools…"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              aria-label="Search specialized agents or tools"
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
                      {agents.length === 0
                        ? `No specialized agents configured for ${selectedHotel.hotelName || 'this property'}.`
                        : 'No agents match your search criteria.'}
                    </td>
                  </tr>
                ) : (
                  filteredAgents.map((agent) => (
                    <tr key={agent.id || agent.name}>
                      <td>
                        <div className="agent-name-cell">
                          <span className="agent-name-title">{agent.name}</span>
                          <span className="badge-pill badge-default" style={{ backgroundColor: '#f0fdf4', color: '#166534', borderColor: '#bbf7d0' }}>
                            Specialized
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
                        <button type="button" className="agent-view-btn" onClick={() => { setFormError(''); setEditMode(true); handleOpenDetails(agent); }}>Edit Agent</button>
                        <button type="button" className="wc-btn-secondary" onClick={() => void deleteAgent(agent)}>Delete</button>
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
                    className="badge-pill badge-default"
                    style={{ backgroundColor: '#f0fdf4', color: '#166534', borderColor: '#bbf7d0' }}
                  >
                    Specialized Agent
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
                <h3 className="agent-modal-section-title">Agent Name</h3>
                {editMode ? (
                  <input
                    className="wc-input"
                    aria-label="Agent name"
                    required
                    maxLength={120}
                    value={selectedAgent.name}
                    onChange={(e) => setSelectedAgent({ ...selectedAgent, name: e.target.value })}
                  />
                ) : <p className="agent-modal-text">{selectedAgent.name}</p>}
              </div>
              <div>
                <h3 className="agent-modal-section-title">Description</h3>
                {editMode ? (
                  <textarea
                    className="wc-input"
                    aria-label="Description"
                    value={selectedAgent.description}
                    onChange={(e) => setSelectedAgent({ ...selectedAgent, description: e.target.value })}
                  />
                ) : <p className="agent-modal-text">{selectedAgent.description}</p>}
              </div>

              <div>
                <h3 className="agent-modal-section-title">Instructions</h3>
                {editMode ? (
                  <textarea
                    className="wc-input"
                    aria-label="Instructions Summary"
                    value={selectedAgent.instructions}
                    onChange={(e) => setSelectedAgent({ ...selectedAgent, instructions: e.target.value })}
                  />
                ) : (
                  <p className="agent-modal-text" style={{ whiteSpace: 'pre-line' }}>
                    {selectedAgent.instructions}
                  </p>
                )}
              </div>

              {editMode && (
                <label>Agent status<select className="wc-input" value={selectedAgent.status} onChange={e => setSelectedAgent({...selectedAgent, status:e.target.value as Agent['status']})}><option value="draft">Draft</option><option value="live">Live</option><option value="off">Off</option></select></label>
              )}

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
                      {editMode && <><label>Tool status<select className="wc-input" value={tool.approval_status} onChange={e => setSelectedAgent({...selectedAgent, tools:selectedAgent.tools.map(t=>t.tool_name===tool.tool_name?{...t,approval_status:e.target.value as typeof t.approval_status}:t)})}><option value="draft">Draft</option><option value="tested">Tested</option><option value="approved">Approved</option></select></label><button type="button" className="wc-btn-secondary" onClick={() => setSelectedAgent({...selectedAgent, tools:selectedAgent.tools.filter(t=>t.tool_name!==tool.tool_name)})}>Remove Tool</button></>}
                    </div>
                  ))
                ) : (
                  <p style={{ fontSize: '13px', color: '#64748b' }}>No tools assigned to this agent.</p>
                )}
              </div>
              {editMode && <button type="button" className="wc-btn-secondary" onClick={() => { setFormError(''); setToolOpen(true); }}>Add Tool</button>}
            </div>

            <div className="agent-modal-footer">
              {formError && <p role="alert" className="login-error">{formError}</p>}
              {editMode && <button type="button" className="wc-btn-primary" onClick={async()=>{if(!accessToken)return;try{const updated=await updateSpecializedAgent(accessToken,selectedAgent);setSelectedAgent(updated);setAgents(items=>items.map(a=>a.id===updated.id?updated:a));setEditMode(false);setFormError('');}catch(e){setFormError(e instanceof Error?e.message:'Update failed');}}}>Save Changes</button>}
            </div>
          </>
        )}
      </dialog>

      {createOpen && <div className="agent-create-overlay" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget && !toolOpen) setCreateOpen(false); }}>
        <section className="agent-create-dialog" role="dialog" aria-modal="true" aria-labelledby="create-agent-title">
          <header className="agent-modal-header"><h2 id="create-agent-title">Create Specialized Agent</h2><button type="button" className="wc-btn-secondary" onClick={() => setCreateOpen(false)}>Close</button></header>
          <form onSubmit={saveAgent}>
            <div className="agent-modal-body">
              {formError && <p role="alert" className="login-error">{formError}</p>}
              <label>Agent name<input className="wc-input" required maxLength={120} value={newName} onChange={(e) => setNewName(e.target.value)} /></label>
              <label>Description<textarea className="wc-input" required maxLength={500} value={newDescription} onChange={(e) => setNewDescription(e.target.value)} /></label>
              <label>Agent instructions<textarea className="wc-input" required value={newInstructions} onChange={(e) => setNewInstructions(e.target.value)} /></label>
              <div><h3 className="agent-modal-section-title">Tools ({newTools.length})</h3>{newTools.map((tool, index) => <p key={`${tool.tool_name}-${index}`}>{tool.tool_name} — Draft</p>)}
                <button type="button" className="wc-btn-secondary" onClick={() => { setFormError(''); setToolOpen(true); }}>Add Tools</button>
              </div>
            </div>
            <footer className="agent-modal-footer"><button type="button" className="wc-btn-secondary" onClick={() => setCreateOpen(false)}>Cancel</button><button type="submit" className="wc-btn-primary" disabled={saving}>{saving ? 'Saving…' : 'Create Agent'}</button></footer>
          </form>
        </section>
      </div>}

      <dialog ref={toolDialogRef} className="agent-create-dialog agent-tool-dialog agent-tool-native-dialog" aria-labelledby="add-tool-title">
        <header className="agent-modal-header"><h2 id="add-tool-title">Add Tool</h2><button type="button" className="wc-btn-secondary" onClick={() => setToolOpen(false)}>Close</button></header>
        <div className="agent-modal-body">
          {formError && <p role="alert" className="login-error">{formError}</p>}
          <label>Tool name<input className="wc-input" required value={toolName} onChange={(e) => setToolName(e.target.value)} /></label>
          <label>Tool description<textarea className="wc-input" required value={toolDescription} onChange={(e) => setToolDescription(e.target.value)} /></label>
          <label>Python function file<input type="file" accept=".py,text/x-python" onChange={(e) => setToolFile(e.target.files?.[0] || null)} /></label>
          {toolFile && <small>{toolFile.name} · {(toolFile.size / 1024).toFixed(1)} KB</small>}
        </div>
        <footer className="agent-modal-footer"><button type="button" className="wc-btn-secondary" onClick={() => setToolOpen(false)}>Cancel</button><button type="button" className="wc-btn-primary" disabled={!toolName.trim() || !toolDescription.trim() || !toolFile} onClick={() => void (selectedAgent ? addToolToSelected() : addTool())}>Add Tool</button></footer>
      </dialog>
    </>
  );
}

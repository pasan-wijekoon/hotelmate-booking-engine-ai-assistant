const BACKEND_API_BASE_URL = (
  import.meta.env.VITE_BACKEND_API_BASE_URL
  || import.meta.env.VITE_BACKEND_API_URL
  || 'http://localhost:8000'
).replace(/\/+$/, '');

export type AgentType = 'supervisor' | 'default' | 'specialized';
export type AgentStatus = 'draft' | 'live' | 'off';
export type ToolApprovalStatus = 'draft' | 'tested' | 'approved';

export interface AgentTool {
  tool_name: string;
  tool_description: string;
  function_location: string;
  approval_status: ToolApprovalStatus;
  code_snippet?: string;
}

export interface Agent {
  id?: string;
  hotel_id?: number | null;
  agent_type: AgentType;
  name: string;
  description: string;
  instructions: string;
  status: AgentStatus;
  tools: AgentTool[];
}

export async function getDefaultAgents(accessToken: string): Promise<Agent[]> {
  const response = await fetch(`${BACKEND_API_BASE_URL}/api/control-panel/agents/default`, {
    method: 'GET',
    headers: {
      Authorization: `Bearer ${accessToken}`,
      Accept: 'application/json',
    },
  });

  if (response.status === 401) {
    throw new Error('Your session has expired. Please sign in again.');
  }

  if (!response.ok) {
    const errorBody = await response.json().catch(() => null);
    throw new Error(errorBody?.detail || 'Failed to load default agents.');
  }

  return response.json();
}

export async function createDefaultAgent(accessToken: string, agent: { name: string; description: string; instructions: string; tools: NewAgentTool[] }): Promise<Agent> {
  const response = await fetch(`${BACKEND_API_BASE_URL}/api/control-panel/agents/default`, {
    method: 'POST', headers: { Authorization: `Bearer ${accessToken}`, 'Content-Type': 'application/json', Accept: 'application/json' },
    body: JSON.stringify(agent),
  });
  if (!response.ok) { const body = await response.json().catch(() => null); throw new Error(body?.detail || 'Failed to create default agent.'); }
  return response.json();
}

export async function getSpecializedAgents(
  accessToken: string,
  hotelId?: number
): Promise<Agent[]> {
  const url = new URL(`${BACKEND_API_BASE_URL}/api/control-panel/agents/specialized`);
  if (typeof hotelId === 'number') {
    url.searchParams.set('hotel_id', String(hotelId));
  }

  const response = await fetch(url.toString(), {
    method: 'GET',
    headers: {
      Authorization: `Bearer ${accessToken}`,
      Accept: 'application/json',
    },
  });

  if (response.status === 401) {
    throw new Error('Your session has expired. Please sign in again.');
  }

  if (!response.ok) {
    const errorBody = await response.json().catch(() => null);
    throw new Error(errorBody?.detail || 'Failed to load specialized agents.');
  }

  return response.json();
}

export interface NewAgentTool {
  tool_name: string;
  tool_description: string;
  file_name: string;
  code_snippet: string;
}

export async function createSpecializedAgent(
  accessToken: string,
  agent: { hotel_id: number; name: string; description: string; instructions: string; tools: NewAgentTool[] }
): Promise<Agent> {
  const response = await fetch(`${BACKEND_API_BASE_URL}/api/control-panel/agents/specialized`, {
    method: 'POST',
    headers: { Authorization: `Bearer ${accessToken}`, 'Content-Type': 'application/json', Accept: 'application/json' },
    body: JSON.stringify(agent),
  });
  if (!response.ok) {
    const errorBody = await response.json().catch(() => null);
    throw new Error(errorBody?.detail || 'Failed to create specialized agent.');
  }
  return response.json();
}

export async function updateSpecializedAgent(accessToken: string, agent: Agent): Promise<Agent> {
  const response = await fetch(`${BACKEND_API_BASE_URL}/api/control-panel/agents/specialized/${agent.id}`, {
    method: 'PUT', headers: { Authorization: `Bearer ${accessToken}`, 'Content-Type': 'application/json', Accept: 'application/json' },
    body: JSON.stringify({ name: agent.name, description: agent.description, instructions: agent.instructions, status: agent.status, tools: agent.tools.map((t) => ({ tool_name: t.tool_name, tool_description: t.tool_description, file_name: t.function_location || `${t.tool_name}.py`, code_snippet: t.code_snippet || '', approval_status: t.approval_status })) }),
  });
  if (!response.ok) { const body = await response.json().catch(() => null); throw new Error(body?.detail || 'Failed to update agent.'); }
  return response.json();
}

export async function deleteSpecializedAgent(accessToken: string, agentId: string): Promise<void> {
  const response = await fetch(`${BACKEND_API_BASE_URL}/api/control-panel/agents/specialized/${agentId}`, {
    method: 'DELETE', headers: { Authorization: `Bearer ${accessToken}`, Accept: 'application/json' },
  });
  if (!response.ok) { const body = await response.json().catch(() => null); throw new Error(body?.detail || 'Failed to delete agent.'); }
}


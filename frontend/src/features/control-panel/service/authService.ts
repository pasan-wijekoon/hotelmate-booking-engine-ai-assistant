import type { ControlPanelTokens } from '../utils/session';

const BACKEND_API_BASE_URL = (
  import.meta.env.VITE_BACKEND_API_BASE_URL
  || import.meta.env.VITE_BACKEND_API_URL
  || 'http://localhost:8000'
).replace(/\/+$/, '');

export async function loginToControlPanel(userName: string, password: string): Promise<ControlPanelTokens> {
  const response = await fetch(`${BACKEND_API_BASE_URL}/api/control-panel/auth/login`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      Accept: 'application/json',
    },
    body: JSON.stringify({ userName, password }),
  });

  const result: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const errorMessage = (
      typeof result === 'object'
      && result !== null
      && 'detail' in result
      && typeof result.detail === 'string'
    ) ? result.detail : `Login failed (${response.status}).`;
    throw new Error(errorMessage);
  }

  if (
    typeof result !== 'object'
    || result === null
    || !('accessToken' in result)
    || typeof result.accessToken !== 'string'
    || !result.accessToken
    || !('refreshToken' in result)
    || typeof result.refreshToken !== 'string'
    || !result.refreshToken
  ) {
    throw new Error('The PMS returned an invalid login response.');
  }

  return {
    accessToken: result.accessToken,
    refreshToken: result.refreshToken,
  };
}

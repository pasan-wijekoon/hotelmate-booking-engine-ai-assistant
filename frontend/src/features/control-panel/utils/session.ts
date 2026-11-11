export interface ControlPanelTokens {
  accessToken: string;
  refreshToken: string;
}

const SESSION_KEY = 'hotelmate-control-panel-tokens';

export function getControlPanelTokens(): ControlPanelTokens | null {
  const savedTokens = sessionStorage.getItem(SESSION_KEY);
  if (!savedTokens) return null;

  try {
    const tokens: unknown = JSON.parse(savedTokens);
    if (
      typeof tokens === 'object'
      && tokens !== null
      && 'accessToken' in tokens
      && typeof tokens.accessToken === 'string'
      && tokens.accessToken.length > 0
      && 'refreshToken' in tokens
      && typeof tokens.refreshToken === 'string'
      && tokens.refreshToken.length > 0
    ) {
      return {
        accessToken: tokens.accessToken,
        refreshToken: tokens.refreshToken,
      };
    }
  } catch {
    sessionStorage.removeItem(SESSION_KEY);
    return null;
  }

  sessionStorage.removeItem(SESSION_KEY);
  return null;
}

export function hasControlPanelSession(): boolean {
  return getControlPanelTokens() !== null;
}

export function saveControlPanelTokens(tokens: ControlPanelTokens): void {
  sessionStorage.setItem(SESSION_KEY, JSON.stringify(tokens));
}

export function clearControlPanelSession(): void {
  sessionStorage.removeItem(SESSION_KEY);
}

import { BACKEND_API_BASE_URL } from '../../../config/backendApi';

export interface WidgetConfig {
  hotel_name: string;
  widget_position: 'left' | 'right';
  launcher_style: 'icon' | 'icon_text';
  logo_url: string;
  brand_color: string;
  text_color: string;
  muted_text_color: string;
  soft_surface_color: string;
  border_color: string;
  link_color: string;
  surface_color: string;
  input_border_color: string;
  placeholder_color: string;
  hover_surface_color: string;
  selected_surface_color: string;
  selected_border_color: string;
  scrollbar_color: string;
  scrollbar_hover_color: string;
  scrollbar_active_color: string;
  danger_color: string;
  danger_surface_color: string;
  send_button_text_color: string;
  send_button_hover_color: string;
  shadow_color: string;
  overlay_color: string;
  greeting: string;
  chips: string[];
}

export const DEFAULT_WIDGET_CONFIG: WidgetConfig = {
  hotel_name: '',
  widget_position: 'right',
  launcher_style: 'icon',
  logo_url: '',
  brand_color: '#00aeef',
  text_color: '#0d2b3b',
  muted_text_color: '#566b78',
  soft_surface_color: '#eef3f6',
  border_color: '#d8e2e8',
  link_color: '#00709f',
  surface_color: '#ffffff',
  input_border_color: '#b9c8d2',
  placeholder_color: '#74868f',
  hover_surface_color: '#e6f7fe',
  selected_surface_color: '#eaf8fe',
  selected_border_color: '#bfe9fa',
  scrollbar_color: '#b7c7d1',
  scrollbar_hover_color: '#93aab8',
  scrollbar_active_color: '#6f8a99',
  danger_color: '#b3261e',
  danger_surface_color: '#fdf2f2',
  send_button_text_color: '#ffffff',
  send_button_hover_color: '#008ec3',
  shadow_color: '#0d2b3b',
  overlay_color: '#0d2b3b',
  greeting: 'Hi, I can help with room availability, rates, bookings and hotel policies. What do you need?',
  chips: [
    'Check room availability',
    'Cancellation policy',
    'Check-in and check-out times',
  ],
};

function parseWidgetConfig(result: unknown): WidgetConfig {
  if (typeof result !== 'object' || result === null) {
    throw new Error('The server returned an invalid widget configuration.');
  }

  const config = result as Record<string, unknown>;
  const widgetPosition = config.widget_position ?? 'right';
  const launcherStyle = config.launcher_style ?? 'icon';
  const stringKeys = [
    'hotel_name',
    'brand_color',
    'text_color',
    'muted_text_color',
    'soft_surface_color',
    'border_color',
    'link_color',
    'surface_color',
    'input_border_color',
    'placeholder_color',
    'hover_surface_color',
    'selected_surface_color',
    'selected_border_color',
    'scrollbar_color',
    'scrollbar_hover_color',
    'scrollbar_active_color',
    'danger_color',
    'danger_surface_color',
    'send_button_text_color',
    'send_button_hover_color',
    'shadow_color',
    'overlay_color',
    'greeting',
  ] as const;
  const colors = stringKeys.filter(key => key !== 'hotel_name' && key !== 'greeting');
  if (
    !stringKeys.every(key => typeof config[key] === 'string')
    || !colors.every(key => /^#[0-9a-fA-F]{6}$/.test(config[key] as string))
    || !(typeof config.logo_url === 'string' || config.logo_url === null)
    || !Array.isArray(config.chips)
    || !config.chips.every(chip => typeof chip === 'string')
    || (widgetPosition !== 'left' && widgetPosition !== 'right')
    || (launcherStyle !== 'icon' && launcherStyle !== 'icon_text')
  ) {
    throw new Error('The server returned an invalid widget configuration.');
  }

  return {
    hotel_name: config.hotel_name as string,
    widget_position: widgetPosition,
    launcher_style: launcherStyle,
    logo_url: typeof config.logo_url === 'string' ? config.logo_url : '',
    brand_color: config.brand_color as string,
    text_color: config.text_color as string,
    muted_text_color: config.muted_text_color as string,
    soft_surface_color: config.soft_surface_color as string,
    border_color: config.border_color as string,
    link_color: config.link_color as string,
    surface_color: config.surface_color as string,
    input_border_color: config.input_border_color as string,
    placeholder_color: config.placeholder_color as string,
    hover_surface_color: config.hover_surface_color as string,
    selected_surface_color: config.selected_surface_color as string,
    selected_border_color: config.selected_border_color as string,
    scrollbar_color: config.scrollbar_color as string,
    scrollbar_hover_color: config.scrollbar_hover_color as string,
    scrollbar_active_color: config.scrollbar_active_color as string,
    danger_color: config.danger_color as string,
    danger_surface_color: config.danger_surface_color as string,
    send_button_text_color: config.send_button_text_color as string,
    send_button_hover_color: config.send_button_hover_color as string,
    shadow_color: config.shadow_color as string,
    overlay_color: config.overlay_color as string,
    greeting: config.greeting as string,
    chips: config.chips as string[],
  };
}

async function requestWidgetConfig(
  path: string,
  accessToken?: string,
  payload?: WidgetConfig,
): Promise<WidgetConfig> {
  const response = await fetch(`${BACKEND_API_BASE_URL}${path}`, {
    method: payload ? 'PUT' : 'GET',
    headers: {
      Accept: 'application/json',
      ...(payload ? { 'Content-Type': 'application/json' } : {}),
      ...(accessToken ? { Authorization: `Bearer ${accessToken}` } : {}),
    },
    ...(payload ? { body: JSON.stringify(payload) } : {}),
  });

  const result: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const message = (
      typeof result === 'object'
      && result !== null
      && 'detail' in result
      && typeof result.detail === 'string'
    ) ? result.detail : `Could not load widget configuration (${response.status}).`;
    throw new Error(message);
  }
  return parseWidgetConfig(result);
}

export function getPublicWidgetConfig(hotelId: number): Promise<WidgetConfig> {
  return requestWidgetConfig(`/api/widget-config/public/${hotelId}`);
}

export function getControlPanelWidgetConfig(
  hotelId: number,
  accessToken: string,
): Promise<WidgetConfig> {
  return requestWidgetConfig(`/api/widget-config/${hotelId}`, accessToken);
}

export function saveControlPanelWidgetConfig(
  hotelId: number,
  accessToken: string,
  config: WidgetConfig,
): Promise<WidgetConfig> {
  return requestWidgetConfig(`/api/widget-config/${hotelId}`, accessToken, config);
}

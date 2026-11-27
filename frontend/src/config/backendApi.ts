const configuredBackendApiBaseUrl = import.meta.env.VITE_BACKEND_API_BASE_URL;

if (!configuredBackendApiBaseUrl) {
  throw new Error('VITE_BACKEND_API_BASE_URL must be configured for the frontend.');
}

export const BACKEND_API_BASE_URL = configuredBackendApiBaseUrl.replace(/\/+$/, '');

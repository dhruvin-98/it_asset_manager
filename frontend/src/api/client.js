// Shared REST transport and session token store.
export const API_BASE_URL = (
  import.meta.env.VITE_API_BASE_URL || import.meta.env.VITE_API_URL || 'http://localhost:8000'
).replace(/\/+$/, '');

const STORAGE_KEY = 'it_asset_access_token';
let token = readStoredToken();
const listeners = new Set();

function readStoredToken() {
  try {
    return sessionStorage.getItem(STORAGE_KEY);
  } catch {
    return null;
  }
}

export function getToken() {
  return token;
}

export function subscribeToken(listener) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export function setToken(nextToken) {
  if (nextToken === token) return;
  token = nextToken;
  try {
    if (token) sessionStorage.setItem(STORAGE_KEY, token);
    else sessionStorage.removeItem(STORAGE_KEY);
  } catch {
    // Continue with an in-memory session if browser storage is unavailable.
  }
  listeners.forEach((listener) => listener());
}

export function invalidateToken(requestToken) {
  // An older request must never clear a newer login.
  if (requestToken && requestToken === token) setToken(null);
}

export class ApiError extends Error {
  constructor(status, payload) {
    super(payload?.message || `Request failed (${status})`);
    this.name = 'ApiError';
    this.status = status;
    this.code = payload?.error_code;
  }
}

/**
 * @param {string} path Backend route beginning with a slash.
 * @param {{method?: string, body?: object, query?: Record<string, string | number | boolean | null | undefined>,
 * signal?: AbortSignal, auth?: boolean, accessToken?: string | null}} [options]
 */
export async function request(path, options = {}) {
  const { method = 'GET', body, query, signal, auth = true, accessToken = getToken() } = options;
  const url = new URL(API_BASE_URL + path, window.location.origin);
  for (const [key, value] of Object.entries(query || {})) {
    if (value !== undefined && value !== null) url.searchParams.set(key, String(value));
  }
  /** @type {Record<string, string>} */
  const headers = { Accept: 'application/json' };
  if (body !== undefined) headers['Content-Type'] = 'application/json';
  if (auth && accessToken) headers.Authorization = `Bearer ${accessToken}`;
  const response = await fetch(url, {
    method, headers,
    signal: signal ? AbortSignal.any([signal, AbortSignal.timeout(15000)]) : AbortSignal.timeout(15000),
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (response.status === 401 && auth) invalidateToken(accessToken);
  const payload = await response.json().catch(() => null);
  if (!response.ok) throw new ApiError(response.status, payload);
  return payload;
}

export const authApi = {
  login: (credentials) => request('/auth/login', { method: 'POST', body: credentials, auth: false }),
  register: (details) => request('/auth/register', { method: 'POST', body: details, auth: false }),
  me: (options) => request('/auth/me', options),
  logout: (accessToken) => request('/auth/logout', { method: 'POST', accessToken }),
};

export const usersApi = {
  list: (query) => request('/users', { query }),
  get: (id) => request(`/users/${id}`),
  create: (body) => request('/users', { method: 'POST', body }),
  update: (id, body) => request(`/users/${id}`, { method: 'PUT', body }),
  deactivate: (id) => request(`/users/${id}`, { method: 'DELETE' }),
};

export const assetsApi = {
  list: (query) => request('/assets', { query }),
  get: (id) => request(`/assets/${id}`),
  create: (body) => request('/assets', { method: 'POST', body }),
  update: (id, body) => request(`/assets/${id}`, { method: 'PUT', body }),
  assign: (id, body) => request(`/assets/${id}/assign`, { method: 'POST', body }),
  reassign: (id, body) => request(`/assets/${id}/reassign`, { method: 'POST', body }),
  returnAsset: (id, body) => request(`/assets/${id}/return`, { method: 'POST', body }),
  history: (id) => request(`/assets/${id}/history`),
};

export const ticketsApi = {
  list: (query) => request('/tickets', { query }),
  get: (id) => request(`/tickets/${id}`),
  create: (body) => request('/tickets', { method: 'POST', body }),
  updateStatus: (id, status) => request(`/tickets/${id}/status`, { method: 'PATCH', body: { status } }),
  assign: (id, assignee_id) => request(`/tickets/${id}/assign`, { method: 'PATCH', body: { assignee_id } }),
  comments: (id) => request(`/tickets/${id}/comments`),
  addComment: (id, body) => request(`/tickets/${id}/comments`, { method: 'POST', body }),
};

export const holidaysApi = {
  list: (query) => request('/holidays', { query }),
};

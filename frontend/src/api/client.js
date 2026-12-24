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

/** @typedef {{method?: string, body?: object, query?: Record<string, string | number | boolean | null | undefined>,
 * signal?: AbortSignal, auth?: boolean, accessToken?: string | null}} RequestOptions */

/**
 * @param {string} path Backend route beginning with a slash.
 * @param {RequestOptions} options
 * @param {string} accept
 */
async function fetchResponse(path, options, accept) {
  const { method = 'GET', body, query, signal, auth = true, accessToken = getToken() } = options;
  const url = new URL(API_BASE_URL + path, window.location.origin);
  for (const [key, value] of Object.entries(query || {})) {
    if (value !== undefined && value !== null) url.searchParams.set(key, String(value));
  }
  /** @type {Record<string, string>} */
  const headers = { Accept: accept };
  if (body !== undefined) headers['Content-Type'] = 'application/json';
  if (auth && accessToken) headers.Authorization = `Bearer ${accessToken}`;
  const response = await fetch(url, {
    method, headers,
    signal: signal ? AbortSignal.any([signal, AbortSignal.timeout(15000)]) : AbortSignal.timeout(15000),
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (response.status === 401 && auth) invalidateToken(accessToken);
  if (!response.ok) throw new ApiError(response.status, await response.json().catch(() => null));
  return response;
}

/**
 * @param {string} path Backend route beginning with a slash.
 * @param {RequestOptions} [options]
 */
export async function request(path, options = {}) {
  const response = await fetchResponse(path, options, 'application/json');
  return response.json().catch(() => null);
}

/**
 * @param {string | null} disposition
 * @param {string} fallback
 */
function csvFilename(disposition, fallback) {
  const header = disposition || '';
  const extended = header.match(/(?:^|;)\s*filename\*\s*=\s*UTF-8''([^;]+)/i);
  const standard = header.match(/(?:^|;)\s*filename\s*=\s*(?:"([^"]*)"|([^;]+))/i);
  let filename = standard?.[1] ?? standard?.[2]?.trim() ?? '';
  if (extended) {
    try { filename = decodeURIComponent(extended[1].trim()); } catch { /* Use the standard filename. */ }
  }
  // Accept a single CSV basename without directory separators or control characters.
  return /^[a-z0-9][a-z0-9._ -]{0,119}\.csv$/i.test(filename)
    && !/^(?:con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\.|$)/i.test(filename)
    ? filename : fallback;
}

/**
 * @param {string} path
 * @param {string} fallback
 * @param {AbortSignal} [signal]
 */
async function downloadCsv(path, fallback, signal) {
  const accessToken = getToken();
  const response = await fetchResponse(path, { signal, accessToken }, 'text/csv');
  if (!/^text\/csv(?:;|$)/i.test(response.headers.get('Content-Type') || '')) {
    throw new Error('Invalid CSV response.');
  }
  const blob = await response.blob();
  if (signal?.aborted || accessToken !== getToken()) {
    throw new DOMException('Download cancelled.', 'AbortError');
  }
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = csvFilename(response.headers.get('Content-Disposition'), fallback);
  link.hidden = true;
  try {
    document.body.appendChild(link);
    link.click();
  } finally {
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
}

export const authApi = {
  login: (credentials) => request('/auth/login', { method: 'POST', body: credentials, auth: false }),
  me: (options) => request('/auth/me', options),
  logout: (accessToken) => request('/auth/logout', { method: 'POST', accessToken }),
};

export const usersApi = {
  list: (query) => request('/users', { query }),
  get: (id) => request(`/users/${id}`),
  create: (body, options = {}) => request('/users', { ...options, method: 'POST', body }),
  update: (id, body) => request(`/users/${id}`, { method: 'PUT', body }),
  deactivate: (id) => request(`/users/${id}`, { method: 'DELETE' }),
};

export const adminUsersApi = {
  list: (query, options = {}) => request('/admin/users', { ...options, query }),
  updateRole: (id, role, options = {}) => request(`/admin/users/${id}/role`, {
    ...options, method: 'PATCH', body: { role },
  }),
  updateStatus: (id, is_active, options = {}) => request(`/admin/users/${id}/status`, {
    ...options, method: 'PATCH', body: { is_active },
  }),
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
  updatePriority: (id, priority) => request(`/tickets/${id}/priority`, { method: 'PATCH', body: { priority } }),
  assign: (id, assignee_id) => request(`/tickets/${id}/assign`, { method: 'PATCH', body: { assignee_id } }),
  history: (id, query, options = {}) => request(`/tickets/${id}/history`, { ...options, query }),
  comments: (id) => request(`/tickets/${id}/comments`),
  addComment: (id, body) => request(`/tickets/${id}/comments`, { method: 'POST', body }),
};

export const holidaysApi = {
  list: (query) => request('/holidays', { query }),
};

export const reportsApi = {
  summary: (options) => request('/reports/summary', options),
  exportTickets: (signal) => downloadCsv('/reports/tickets.csv', 'tickets.csv', signal),
  exportAssets: (signal) => downloadCsv('/reports/assets.csv', 'assets.csv', signal),
};

export const activityLogsApi = {
  list: (query, options = {}) => request('/activity-logs', { ...options, query }),
};

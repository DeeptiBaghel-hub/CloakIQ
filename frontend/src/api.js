import { messageFrom, STARTING } from './errors.js';
import { parseSSE } from './sse.js';

const BASE = import.meta.env.VITE_API_URL || '/api';

let onUnauthorized = () => {};
export const setUnauthorizedHandler = (fn) => {
  onUnauthorized = fn;
};

const fail = (message, status) => Object.assign(new Error(message), { status });

async function request(path, options = {}) {
  let res;
  try {
    res = await fetch(`${BASE}${path}`, {
      credentials: 'include',
      // a FormData body needs the browser to set its own multipart Content-Type (with the boundary)
      headers: options.body instanceof FormData ? {} : { 'Content-Type': 'application/json' },
      ...options,
    });
  } catch {
    throw fail('Could not reach the server. Check your connection and try again.', 0);
  }
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    if (res.status === 401 && !path.startsWith('/auth/')) onUnauthorized();
    throw fail(messageFrom(body, res.status), res.status);
  }
  if (res.status === 204) return null;
  return res.json().catch(() => {
    throw fail(STARTING, 503);
  });
}

export const login = (email, password) =>
  request('/auth/login', { method: 'POST', body: JSON.stringify({ email, password }) });
export const logout = () => request('/auth/logout', { method: 'POST' });
export const getMe = () => request('/auth/me');

/** 'demo' when the server runs the scripted stand-in model, 'openai' for a real one, null if unknown. */
export async function getLlmMode() {
  try {
    const res = await fetch(`${BASE}/ready`);
    return res.ok ? (await res.json()).llmMode ?? null : null;
  } catch {
    return null;
  }
}
export const getAudit = () => request('/audit?limit=100');
export const getUsers = () => request('/users');
export const createUser = (user) =>
  request('/users', { method: 'POST', body: JSON.stringify(user) });
export const changePassword = (currentPassword, newPassword) =>
  request('/auth/change-password', {
    method: 'POST',
    body: JSON.stringify({ current_password: currentPassword, new_password: newPassword }),
  });
export const getDocuments = () => request('/documents');
export const uploadDocument = (document) =>
  request('/documents', { method: 'POST', body: JSON.stringify(document) });
/** Asks the server to read a PDF / Word / text file. Nothing is stored; returns {title, content, kind, pages, words}. */
export const extractDocument = (file) => {
  const form = new FormData();
  form.append('file', file);
  return request('/documents/extract', { method: 'POST', body: form });
};
export const deleteDocument = (id) =>
  request(`/documents/${encodeURIComponent(id)}`, { method: 'DELETE' });

/** Streams the agent's progress for one question. Calls onEvent for every event; resolves when the stream ends. */
export async function streamChat(question, onEvent, signal) {
  let res;
  try {
    res = await fetch(`${BASE}/chat`, {
      method: 'POST',
      credentials: 'include',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ question }),
      signal,
    });
  } catch (err) {
    if (err.name === 'AbortError') return;
    throw fail('Could not reach the server. Check your connection and try again.', 0);
  }
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    if (res.status === 401) onUnauthorized();
    throw fail(messageFrom(body, res.status), res.status);
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const parsed = parseSSE(buffer);
      buffer = parsed.rest;
      parsed.events.forEach(onEvent);
    }
  } catch (err) {
    if (err.name !== 'AbortError') throw fail('The connection was interrupted. Please ask again.', 0);
  }
}

import { toast } from './ui.js';

const BASE = import.meta.env.VITE_API_URL || '';
let token = localStorage.getItem('pk-token');

export const hasToken = () => !!token;
export function setToken(t) {
  token = t;
  if (t) localStorage.setItem('pk-token', t); else localStorage.removeItem('pk-token');
}

export async function api(path, { method = 'GET', body, headers = {}, contentType } = {}) {
  // Free hosts put idle servers to sleep; tell the user why the first request is slow.
  const wake = setTimeout(() => toast('Waking the server, this can take up to a minute...', 8000), 4000);
  let res;
  try {
    res = await fetch(BASE + '/api' + path, {
      method,
      headers: { ...(body instanceof Blob ? (contentType ? { 'Content-Type': contentType } : {}) : { 'Content-Type': contentType || 'application/json' }),
        ...(token ? { Authorization: 'Bearer ' + token } : {}), ...headers },
      body: body === undefined ? undefined : body instanceof Blob ? body : JSON.stringify(body)
    });
  } catch {
    throw new Error('Cannot reach the server. Check your connection.');
  } finally {
    clearTimeout(wake);
  }
  if (res.status === 401 && token && !path.startsWith('/auth/')) {
    setToken(null);
    location.reload();
    throw new Error('Please sign in again.');
  }
  if (!res.ok) {
    let msg = 'Something went wrong.';
    try {
      const j = await res.json();
      msg = typeof j.detail === 'string' ? j.detail : (j.detail || []).map(d => d.msg).join('. ') || msg;
    } catch { /* keep default */ }
    throw new Error(msg);
  }
  return res.status === 204 ? null : res.json();
}

export async function apiBlob(path) {
  let res;
  try {
    res = await fetch(BASE + '/api' + path, {
      headers: token ? { Authorization: 'Bearer ' + token } : {}
    });
  } catch {
    throw new Error('Cannot reach the server. Check your connection.');
  }
  if (res.status === 401 && token) {
    setToken(null);
    location.reload();
    throw new Error('Please sign in again.');
  }
  if (!res.ok) {
    let msg = 'Could not load the file.';
    try {
      const j = await res.json();
      msg = typeof j.detail === 'string' ? j.detail : (j.detail || []).map(d => d.msg).join('. ') || msg;
    } catch { /* keep default */ }
    throw new Error(msg);
  }
  return res.blob();
}

export async function downloadFile(path, filename) {
  const res = await fetch(BASE + '/api' + path, {
    headers: token ? { Authorization: 'Bearer ' + token } : {}
  });
  if (!res.ok) {
    let message = 'Could not download the file.';
    try { message = (await res.json()).detail || message; } catch { /* use the safe default */ }
    throw new Error(message);
  }
  const url = URL.createObjectURL(await res.blob());
  const link = document.createElement('a');
  link.href = url; link.download = filename; link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/** Live updates (chat). Reconnects automatically with backoff. Returns a function that closes it. */
export function openSocket(onMessage, onOpen, onClose) {
  const origin = (BASE || location.origin).replace(/^http/, 'ws');
  let ws, closed = false, tries = 0;
  const connect = () => {
    ws = new WebSocket(`${origin}/ws?token=${encodeURIComponent(token)}`);
    ws.onopen = () => { tries = 0; onOpen && onOpen(); };
    ws.onmessage = e => { try { onMessage(JSON.parse(e.data)); } catch { /* ignore */ } };
    ws.onclose = () => {
      if (closed) return;
      onClose && onClose();
      setTimeout(connect, Math.min(15000, 1000 * 2 ** tries++));
    };
  };
  connect();
  const close = () => { closed = true; ws && ws.close(); };
  close.isOpen = () => !!ws && ws.readyState === WebSocket.OPEN;
  close.send = value => {
    if (!ws || ws.readyState !== WebSocket.OPEN) return false;
    ws.send(JSON.stringify(value));
    return true;
  };
  return close;
}

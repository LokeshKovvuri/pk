import './styles.css';
import { api, hasToken, openSocket, setToken } from './api.js';
import { $, applyTheme, esc } from './ui.js';
import { checkAlerts } from './alerts.js';
import * as auth from './pages/auth.js';
import * as promises from './pages/promises.js';
import * as insights from './pages/insights.js';
import * as feed from './pages/feed.js';
import * as hub from './pages/hub.js';
import * as me from './pages/me.js';
import * as admin from './pages/admin.js';

const PAGES = { promises, insights, feed, chats: hub, admin, me };
const ICONS = {
  promises: '<path d="M9 12l2 2 4-5"/><rect x="3" y="4" width="18" height="16" rx="4"/>',
  insights: '<path d="M4 19h16M7 15V9m5 6V5m5 10v-3"/>',
  feed: '<rect x="4" y="4" width="16" height="16" rx="4"/><path d="M8 9h8m-8 4h8m-8 4h4"/>',
  chats: '<path d="M20 12a7 7 0 0 1-7 7H7l-3 2v-8a8 8 0 1 1 16-1Z"/><path d="M8 12h8"/>',
  me: '<circle cx="12" cy="8" r="4"/><path d="M4 20a8 8 0 0 1 16 0"/>',
  admin: '<path d="M12 3l8 4v6c0 4-4 7-8 9-4-2-8-5-8-9V7l8-4Z"/><path d="m9 12 2 2 4-4"/>'
};
const icon = k => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONS[k]}</svg>`;
const TITLES = { promises: 'Your promises', insights: 'Your insights', feed: 'Community feed', chats: 'Your connections', me: 'Your profile', admin: 'Administration' };
const TABS = [['promises', 'Promises'], ['insights', 'Insights'], ['feed', 'Feed'], ['chats', 'Chats'], ['me', 'Me']];

const listeners = {};
const bus = {
  on(type, fn) { (listeners[type] = listeners[type] || new Set()).add(fn); return () => listeners[type].delete(fn); },
  emit(type, data) { (listeners[type] || []).forEach(fn => fn(data)); }
};

let user, tab = 'promises', cleanup, closeSocket, pendingCallInvite = null;

async function refreshHeader() {
  try {
    const s = await api('/stats');
    $('#pct').textContent = s.kept_pct == null ? '\u2013' : `${s.kept_pct}%`;
    $('#ring').style.setProperty('--pct', s.kept_pct || 0);
    const d = new Date().toLocaleDateString(undefined, { weekday: 'short', month: 'short', day: 'numeric' });
    $('#sub').textContent = `${d} \u00b7 ${s.open} open ${s.open === 1 ? 'promise' : 'promises'}`;
  } catch { /* header is cosmetic */ }
}

function logout() {
  closeSocket && closeSocket();
  setToken(null);
  location.reload();
}

const ctx = { get user() { return user; }, bus, refreshHeader, logout, go: t => show(t),
  sendSocket: event => closeSocket && closeSocket.send(event),
  isSocketOpen: () => !!closeSocket && closeSocket.isOpen(),
  takeIncomingCallInvite: () => {
    const invite = pendingCallInvite;
    pendingCallInvite = null;
    return invite;
  },
  setUser: u => { user = u; $('#hi').textContent = `Hi ${u.name.split(' ')[0]}`; } };

function show(t) {
  tab = t;
  cleanup && cleanup();
  document.querySelectorAll('.nav button').forEach(b => {
    const active = b.dataset.t === t;
    b.classList.toggle('on', active);
    if (active) b.setAttribute('aria-current', 'page'); else b.removeAttribute('aria-current');
  });
  $('#page-title').textContent = TITLES[t];
  // A fresh element per page, so listeners from the previous page can never fire on this one.
  const page = document.createElement('div');
  page.id = 'page';
  page.dataset.view = t;
  $('#page').replaceWith(page);
  scrollTo(0, 0);
  cleanup = PAGES[t].mount(page, ctx);
}

function startApp(u) {
  user = u;
  const tabs = u.is_admin ? [...TABS.slice(0, -1), ['admin', 'Admin'], TABS[TABS.length - 1]] : TABS;
  $('#app').innerHTML = `<main class="app-main">
    <div class="shell-label">PROMISE KEEPER <span>YOUR SPACE</span></div>
    <div class="hd"><div class="b" style="align-items:center;gap:14px">
      <div class="ring" id="ring"><div id="pct">\u2013</div></div>
      <div class="grow"><div class="eyebrow">YOUR RELIABILITY</div><div class="hi" id="hi">Hi ${esc(u.name.split(' ')[0])}</div><div class="m" id="sub"></div></div>
    </div></div>
    <h1 class="page-title" id="page-title"></h1><div id="page"></div>
  </main>
  <nav class="nav" aria-label="Main"><div class="nav-brand"><span class="brand-symbol">✓</span><div>Promise<br>Keeper</div></div><div class="nav-links">${tabs.map(([k, l]) => `<button data-t="${k}">${icon(k)}<span>${l}</span></button>`).join('')}</div><div class="nav-footer">Make every promise count.</div></nav>`;
  $('.nav').addEventListener('click', e => { const b = e.target.closest('button'); if (b) show(b.dataset.t); });
  closeSocket = openSocket(m => {
    if (m.type === 'call_invite' && tab !== 'chats') {
      pendingCallInvite = m;
      show('chats');
      return;
    }
    bus.emit(m.type, m);
  }, () => bus.emit('socket-open'), () => bus.emit('socket-close'));
  refreshHeader();
  show(tab);
  checkAlerts().catch(() => {});
  setInterval(() => checkAlerts().catch(() => {}), 5 * 60 * 1000);
}

async function boot() {
  applyTheme();
  if (new URLSearchParams(location.hash.slice(1)).has('reset') ||
      new URLSearchParams(location.search).has('reset')) setToken(null);
  if ('serviceWorker' in navigator && location.protocol.startsWith('http')) {
    navigator.serviceWorker.register('/sw.js').catch(() => {});
  }
  if (hasToken()) {
    try { return startApp(await api('/me')); } catch { setToken(null); }
  }
  auth.mount($('#app'), { onAuthed: async () => startApp(await api('/me')) });
}

boot();

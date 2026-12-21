import { api, setToken } from '../api.js';
import { $, actions, copyText, esc } from '../ui.js';

export function mount(root, { onAuthed }) {
  const resetToken = new URLSearchParams(location.hash.slice(1)).get('reset') ||
    new URLSearchParams(location.search).get('reset');
  let mode = resetToken ? 'confirm' : 'login', pending = null, notice = '', busy = false;
  // Keep auth listeners on a dedicated subtree that is discarded when the app
  // shell replaces it. They must never capture the signed-in app's Enter keys.
  const screen = document.createElement('div');
  root.replaceChildren(screen);

  const field = (id, label, type = 'text', extra = '') =>
    `<label for="${id}">${label}</label><input id="${id}" type="${type}" required ${extra}>`;

  const intro = `<aside class="auth-intro"><div class="auth-logo"><span class="brand-symbol">✓</span> Promise Keeper</div>
    <div class="auth-hero"><span class="auth-kicker">TRUST, ONE PROMISE AT A TIME</span><h2>Little promises.<br>Lasting connections.</h2><p>Stay accountable, celebrate progress, and keep the people who matter close.</p>
    <div class="auth-art" aria-hidden="true"><div class="art-card"><i>✓</i><div><strong>Keep your word</strong><small>Turn intentions into actions</small></div></div><div class="art-card art-offset"><i>♡</i><div><strong>Grow together</strong><small>Build stronger connections</small></div></div></div></div>
    <small class="auth-foot">MAKE EVERY PROMISE COUNT.</small></aside>`;
  function draw() {
    const m = mode;
    screen.innerHTML = `<div id="auth">${intro}<div class="auth-form"><div class="ac"><div class="mobile-auth-logo"><span class="brand-symbol">✓</span> Promise Keeper</div>
      <h1 id="auth-heading" tabindex="-1">${m === 'login' ? 'Welcome back' : m === 'register' ? 'Create your account' : m === 'request' ? 'Email password reset' : m === 'sent' ? 'Check your email' : 'Reset password'}</h1>
      <p class="sub">Keep your word. Know who keeps theirs.</p>
      ${notice ? `<p class="note" role="status">${notice}</p>` : ''}
      <form id="a-form" aria-labelledby="auth-heading">
      ${m === 'register' ? field('a-name', 'Your name', 'text', 'maxlength="40" autocomplete="name"') +
        field('a-username', 'Username', 'text', 'maxlength="20" autocapitalize="none" autocomplete="username" placeholder="letters, numbers, underscore"') : ''}
      ${m !== 'confirm' && m !== 'sent' ? field('a-email', 'Email', 'email', 'maxlength="120" autocomplete="email"') : ''}
      ${m === 'reset' ? field('a-key', 'Recovery key', 'text', 'placeholder="XXXX-XXXX-XXXX-XXXX" autocomplete="off"') : ''}
      ${['login', 'register', 'reset', 'confirm'].includes(m) ? field('a-pass', m === 'login' || m === 'register' ? 'Password' : 'New password', 'password', `maxlength="128" autocomplete="${m === 'login' ? 'current-password' : 'new-password'}"`) + '<button type="button" class="password-toggle" data-act="toggle-password" aria-pressed="false">Show password</button>' : ''}
      <p class="err" id="a-err" role="alert"></p>
      ${['login', 'register', 'request', 'reset', 'confirm'].includes(m) ? `<button type="submit" class="wide go" id="a-submit">${m === 'login' ? 'Log in' : m === 'register' ? 'Create account' : m === 'request' ? 'Send reset link' : 'Reset password'}</button>` : ''}
      ${m !== 'sent' ? `<button type="button" class="wide" data-act="switch" style="border-color:transparent">${m === 'login' ? 'New here? Create an account' : 'Back to log in'}</button>` : '<button type="button" class="wide go" data-act="switch">Back to log in</button>'}
      ${m === 'login' ? '<button type="button" class="wide" data-act="request" style="border-color:transparent">Email me a password reset link</button><button type="button" class="wide" data-act="reset" style="border-color:transparent">Use my recovery key instead</button>' : ''}
    </form></div></div></div>`;
  }

  function showKey(key) {
    screen.innerHTML = `<div id="auth">${intro}<div class="auth-form"><div class="ac"><div class="mobile-auth-logo"><span class="brand-symbol">✓</span> Promise Keeper</div>
      <h2 id="recovery-heading" tabindex="-1">Save your recovery key</h2>
      <p class="note">This is the only way to reset a forgotten password. It will not be shown again, so store it somewhere safe.</p>
      <div class="rkey">${esc(key)}</div>
      <button class="wide" data-act="copy">Copy key</button>
      <button class="wide go" data-act="done">I saved it, continue</button>
    </div></div></div>`;
    $('#recovery-heading', screen).focus();
  }

  actions(screen, async (act, btn) => {
    if (busy) return;
    if (act === 'toggle-password') {
      const input = $('#a-pass');
      const visible = input.type === 'password';
      input.type = visible ? 'text' : 'password';
      btn.textContent = visible ? 'Hide password' : 'Show password';
      btn.setAttribute('aria-pressed', String(visible));
      return;
    }
    if (act === 'switch') { mode = mode === 'login' ? 'register' : 'login'; notice = ''; draw(); $('#auth-heading', screen).focus(); return; }
    if (act === 'request') { mode = 'request'; notice = ''; draw(); $('#auth-heading', screen).focus(); return; }
    if (act === 'reset') { mode = 'reset'; notice = ''; draw(); $('#auth-heading', screen).focus(); return; }
    if (act === 'copy') { btn.textContent = (await copyText($('.rkey').textContent)) ? 'Copied' : 'Select the key and copy it'; return; }
    if (act === 'done') { return onAuthed(pending); }
  });
  screen.addEventListener('submit', async event => {
      if (event.target.id !== 'a-form') return;
      event.preventDefault();
      if (busy) return;
      const btn = $('#a-submit', screen);
      const err = $('#a-err', screen);
      if (!btn || !event.target.reportValidity()) return;
      busy = true;
      event.target.setAttribute('aria-busy', 'true');
      err.textContent = '';
      const v = id => ($(id, screen) ? $(id, screen).value.trim() : '');
      const email = v('#a-email'), password = $('#a-pass', screen)?.value || '';
      btn.disabled = true;
      try {
        let res;
        if (mode === 'login') res = await api('/auth/login', { method: 'POST', body: { email, password } });
        else if (mode === 'register') res = await api('/auth/register', { method: 'POST', body: { name: v('#a-name'), username: v('#a-username').toLowerCase(), email, password } });
        else if (mode === 'request') {
          await api('/auth/password-reset/request', { method: 'POST', body: { email } });
          mode = 'sent'; notice = 'If that email has an account, password reset instructions have been sent.'; draw(); $('#auth-heading', screen).focus(); return;
        } else if (mode === 'confirm') {
          if (!resetToken) throw new Error('This password reset link is invalid.');
          await api('/auth/password-reset/confirm', { method: 'POST', body: { token: resetToken, new_password: password } });
          history.replaceState(null, '', location.pathname);
          mode = 'login'; notice = 'Password reset. You can now sign in.'; draw(); $('#auth-heading', screen).focus(); return;
        } else res = await api('/auth/reset', { method: 'POST', body: { email, recovery_key: v('#a-key'), new_password: password } });
        setToken(res.token);
        pending = res.user;
        if (res.recovery_key) showKey(res.recovery_key); else await onAuthed(res.user);
      } catch (e) { err.textContent = e.message; } finally {
        busy = false; btn.disabled = false; event.target.removeAttribute('aria-busy');
      }
  });
  draw();
}

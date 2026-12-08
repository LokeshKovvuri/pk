import { api, apiBlob, downloadFile, setToken } from '../api.js';
import { $, actions, attr, avatar, confirmTap, copyText, esc, getTheme, setTheme, toast } from '../ui.js';
import { alertsOn, disableAlerts, enableAlerts } from '../alerts.js';

export function mount(root, ctx) {
  let me, stats;
  let profilePhotoUrl = null, followList = null, followListType = '', recoveryKey = null, disposed = false;

  function draw() {
    const badges = [['1', 'First promise', stats.closed >= 1], [String(me.streak_goal), `${me.streak_goal}-day goal`, stats.best_streak >= me.streak_goal],
      ['10', '10 kept', stats.kept >= 10], ['\u2713', 'Perfect month', stats.months.some(m => m.kept >= 5 && m.missed === 0)]];
    const theme = getTheme();
    root.innerHTML = `<div class="group">Profile</div><div class="p">
      <div class="b" style="align-items:center;gap:14px">${profilePhotoUrl ? `<img class="profile-photo" src="${attr(profilePhotoUrl)}" alt="Your profile picture">` : avatar(me.name, 56)}<div class="grow"><div class="n" style="font-weight:800;font-size:20px">@${esc(me.username)}</div><div class="meta">${esc(me.email)}</div></div></div>
      <input id="profile-photo" class="sr-only" type="file" accept="image/jpeg,image/png,image/gif,image/webp" aria-label="Choose a profile picture">
      <div class="row"><button type="button" data-act="choose-avatar">Change profile picture</button>${me.avatar_url ? '<button type="button" data-act="remove-avatar">Remove picture</button>' : ''}</div>
      <label for="mn">Name</label><input id="mn" maxlength="40" value="${attr(me.name)}">
      <label for="mbio">Bio</label><textarea id="mbio" maxlength="280" rows="3" placeholder="A little about you">${attr(me.bio || '')}</textarea>
      <button class="wide go" data-act="save-profile">Save profile</button></div>
      <div class="group">Status</div><div class="p"><div class="meta">${me.status ? `Showing to friends: <b>${esc(me.status)}</b>${me.status_until ? ' \u00b7 clears ' + new Date(me.status_until).toLocaleString(undefined, { weekday: 'short', hour: 'numeric', minute: '2-digit' }) : ''}` : 'No status right now. Friends see it next to your name.'}</div>
      <div class="chips wrap" role="group" aria-label="Quick statuses">${['Available', 'Busy', 'At work', 'Out of town', 'Keeping my word'].map(t => `<button type="button" data-act="preset" data-t="${t}">${t}</button>`).join('')}</div>
      <label for="ms">Custom status</label><input id="ms" maxlength="100" placeholder="What are you up to?" value="${attr(me.status)}">
      <label for="mh">Clear after</label><select id="mh"><option value="1">1 hour</option><option value="4">4 hours</option><option value="24" selected>24 hours</option><option value="0">Never</option></select>
      <div class="row"><button type="button" data-act="clearstatus">Clear</button><button class="go" type="button" data-act="status">Save status</button></div></div>
      <div class="group">Badges</div><div class="p"><div class="badges">${badges.map(([n, l, on]) => `<div class="badge ${on ? '' : 'off'}"><div class="av ${on ? 't0' : 't3'}" style="width:52px;height:52px;font-size:20px;margin:0 auto">${n}</div><div class="m">${l}</div></div>`).join('')}</div></div>
      <div class="group">Streak goal</div><div class="p"><div class="meta">Current streak: ${stats.streak} / ${me.streak_goal} kept promises.</div>
      <div class="bar"><i style="width:${Math.min(100, Math.round(100 * stats.streak / me.streak_goal))}%"></i></div>
      <label for="streak-goal">Goal length (days)</label><input id="streak-goal" type="number" min="1" max="365" value="${me.streak_goal}">
      <button class="wide go" data-act="streak">Save streak goal</button></div>
      <div class="group">Followers and following</div><div class="p">
      <div class="meta">${me.follower_count} followers \u00b7 following ${me.following_count}</div>
      <div class="row wrap"><button type="button" data-act="show-followers">View followers</button><button type="button" data-act="show-following">View following</button>${followList ? '<button type="button" data-act="hide-follow-list">Close list</button>' : ''}</div>
      ${followList ? `<ul class="profile-follow-list" aria-label="${followListType === 'followers' ? 'Your followers' : 'People you follow'}">${followList.length ? followList.map(person => `<li>${avatar(person.name, 32)}<span>${esc(person.name)} <span class="meta">@${esc(person.username)}</span></span></li>`).join('') : '<li class="meta">No people to show yet.</li>'}</ul>` : ''}</div>
      <div class="group">Reminders</div><div class="p"><div class="b" style="align-items:center"><div class="grow"><div class="t" style="font-weight:600">Due-date alerts</div><div class="meta">Local alerts work while this app is open. Background push needs browser permission and VAPID keys configured by the service operator.</div></div>
      <button class="sw ${alertsOn() ? 'on' : ''}" role="switch" aria-checked="${alertsOn()}" aria-label="Due-date alerts" data-act="alerts"></button></div><p class="err" id="aerr" role="alert"></p></div>
      <div class="group">Appearance</div><div class="seg">${['auto', 'light', 'dark'].map(t => `<button data-act="theme" data-t="${t}" class="${theme === t ? 'on' : ''}">${t[0].toUpperCase() + t.slice(1)}</button>`).join('')}</div>
      <div class="group">Security</div><div class="p">
      <div class="meta">Passwords and recovery keys are stored as hashes. Changing either revokes your existing sign-in tokens.</div>
      <label for="security-current">Current password</label><input id="security-current" type="password" maxlength="128" autocomplete="current-password">
      <label for="security-new">New password</label><input id="security-new" type="password" minlength="8" maxlength="128" autocomplete="new-password">
      <button class="wide go" type="button" data-act="change-password">Change password</button>
      <hr><div class="meta">Your recovery key is shown only when you create or rotate it. Store it somewhere safe; it can reset your password.</div>
      <label for="recovery-current">Current password to rotate recovery key</label><input id="recovery-current" type="password" maxlength="128" autocomplete="current-password">
      <button class="wide" type="button" data-act="rotate-recovery">Rotate recovery key</button>
      ${recoveryKey ? `<div class="rkey" role="status" aria-label="New recovery key">${esc(recoveryKey)}</div><div class="row"><button type="button" data-act="copy-recovery">Copy recovery key</button><button type="button" data-act="hide-recovery">I saved it</button></div>` : ''}
      </div>
      <div class="group">Account</div><div class="p"><div class="meta">Your name, username and status can be found by other users. Posts, stories and chats are visible only to friends. Blocked people: ${me.blocked_count}.</div>
      ${me.blocked_count ? '<button class="wide" data-act="unblock">Clear block list</button>' : ''}
      <button class="wide" data-act="export">Download my promises (JSON)</button>
      <button class="wide" data-act="export-csv">Download CSV</button><button class="wide" data-act="export-ics">Add due dates to calendar (ICS)</button>
      <button class="wide" data-act="logout">Log out</button></div>`;
  }

  actions(root, async (act, b) => {
    if (act === 'save-profile') {
      me = { ...me, ...(await api('/me', { method: 'PATCH', body: {
        name: $('#mn', root).value.trim(), bio: $('#mbio', root).value.trim()
      } })) };
      ctx.setUser(me); toast('Saved'); return draw();
    }
    if (act === 'choose-avatar') { $('#profile-photo', root).click(); return; }
    if (act === 'remove-avatar') {
      await api('/me/avatar', { method: 'DELETE' });
      if (profilePhotoUrl) URL.revokeObjectURL(profilePhotoUrl);
      profilePhotoUrl = null;
      me = await api('/me');
      return draw();
    }
    if (act === 'show-followers' || act === 'show-following') {
      followListType = act === 'show-followers' ? 'followers' : 'following';
      followList = await api(`/users/${me.id}/${followListType}`);
      return draw();
    }
    if (act === 'hide-follow-list') { followList = null; followListType = ''; return draw(); }
    if (act === 'change-password') {
      const current_password = $('#security-current', root).value;
      const new_password = $('#security-new', root).value;
      const result = await api('/auth/password/change', { method: 'POST', body: { current_password, new_password } });
      setToken(result.token); ctx.setUser(result.user);
      me = await api('/me');
      toast('Password changed. Other sign-ins were revoked.');
      return draw();
    }
    if (act === 'rotate-recovery') {
      const current_password = $('#recovery-current', root).value;
      const result = await api('/auth/recovery-key/rotate', { method: 'POST', body: { current_password } });
      setToken(result.token); ctx.setUser(result.user);
      me = await api('/me'); recoveryKey = result.recovery_key;
      toast('Recovery key rotated. Save the new key now.');
      return draw();
    }
    if (act === 'copy-recovery' && recoveryKey) {
      toast(await copyText(recoveryKey) ? 'Recovery key copied.' : 'Could not copy the recovery key.');
      return;
    }
    if (act === 'hide-recovery') { recoveryKey = null; return draw(); }
    if (act === 'streak') {
      const goal = +$('#streak-goal', root).value;
      if (!Number.isInteger(goal) || goal < 1 || goal > 365) return toast('Choose a goal from 1 to 365 days.');
      me = { ...me, ...(await api('/me', { method: 'PATCH', body: { streak_goal: goal } })) };
      stats = { ...stats, streak_goal: goal };
      toast('Streak goal saved'); return draw();
    }
    if (act === 'preset') { $('#ms', root).value = b.dataset.t; return; }
    if (act === 'status' || act === 'clearstatus') {
      const text = act === 'clearstatus' ? '' : $('#ms', root).value.trim();
      me = { ...me, ...(await api('/me', { method: 'PATCH', body: { status: text, status_hours: +$('#mh', root).value } })) };
      toast(text ? 'Status saved' : 'Status cleared'); return draw();
    }
    if (act === 'alerts') {
      try { if (alertsOn()) await disableAlerts(); else await enableAlerts(); } catch (e) { $('#aerr', root).textContent = e.message; return; }
      return draw();
    }
    if (act === 'theme') { setTheme(b.dataset.t); return draw(); }
    if (act === 'unblock') { await api('/blocks', { method: 'DELETE' }); me = await api('/me'); return draw(); }
    if (act === 'export') {
      const [open, closed] = await Promise.all([api('/promises?status=open'), api('/promises?status=closed')]);
      const a = document.createElement('a');
      a.href = URL.createObjectURL(new Blob([JSON.stringify([...open, ...closed], null, 2)], { type: 'application/json' }));
      a.download = 'promise-keeper-export.json'; a.click(); URL.revokeObjectURL(a.href); return;
    }
    if (act === 'export-csv') return downloadFile('/promises/export.csv', 'promise-keeper.csv');
    if (act === 'export-ics') return downloadFile('/promises/export.ics', 'promise-keeper.ics');
    if (act === 'logout') { if (!confirmTap(b, 'Tap again to log out')) return; ctx.logout(); }
  });

  root.addEventListener('change', async e => {
    if (e.target.id !== 'profile-photo') return;
    const file = e.target.files && e.target.files[0];
    e.target.value = '';
    if (!file) return;
    try {
      me = await api('/me/avatar', { method: 'PUT', body: file, contentType: file.type });
      const image = await apiBlob(`/users/${me.id}/avatar`);
      if (disposed) return;
      if (profilePhotoUrl) URL.revokeObjectURL(profilePhotoUrl);
      profilePhotoUrl = URL.createObjectURL(image);
      draw();
      toast('Profile picture saved.');
    } catch (error) { toast(error.message); }
  });

  Promise.all([api('/me'), api('/stats')]).then(async ([m, s]) => {
    me = m; stats = s;
    if (me.avatar_url) {
      try {
        const image = await apiBlob(`/users/${me.id}/avatar`);
        if (disposed) return;
        profilePhotoUrl = URL.createObjectURL(image);
      } catch (error) { toast(error.message); }
    }
    if (!disposed) draw();
  }).catch(e => toast(e.message));
  return () => {
    disposed = true;
    if (profilePhotoUrl) URL.revokeObjectURL(profilePhotoUrl);
  };
}

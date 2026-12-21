import { api, apiBlob } from '../api.js';
import { $, actions, attr, avatar, confirmTap, esc, toast } from '../ui.js';
import { filterAndSortPeople, friendCardMarkup } from '../social.js';

export function mount(root, ctx) {
  let friends = [], reqs = { incoming: [], outgoing: [] };
  let searchResult = '', loading = true, loadError = '';
  let searchFollowListHtml = '', searchUserId = null;
  let profileAvatarUrl = null, disposed = false;

  function foundUserMarkup(u) {
    if (searchUserId === u.id && profileAvatarUrl) u.avatarObjectUrl = profileAvatarUrl;
    searchUserId = u.id;
    return `<article class="p search-result"><div class="person-main">${avatar(u.name, 40, u.avatarObjectUrl)}<div class="grow"><div class="t">${esc(u.name)}</div><div class="meta">@${esc(u.username)}</div>${u.bio ? `<div class="meta">${esc(u.bio)}</div>` : ''}<div class="meta">${u.follower_count} followers \u00b7 following ${u.following_count}</div></div></div>
      <div class="act"><button class="keep" data-act="follow" data-id="${u.id}" data-following="${u.is_following}">${u.is_following ? 'Unfollow' : 'Follow'}</button><button type="button" data-act="show-user-follow-list" data-id="${u.id}" data-kind="followers">View followers</button><button type="button" data-act="show-user-follow-list" data-id="${u.id}" data-kind="following">View following</button><button class="keep" data-act="add" data-name="${attr(u.username)}">Send friend request</button></div>
      ${searchFollowListHtml && searchUserId === u.id ? `<div class="profile-follow-list" role="status">${searchFollowListHtml}</div>` : ''}</article>`;
  }

  async function loadProfileAvatar(u) {
    if (!u.avatar_url) return;
    try {
      const blob = await apiBlob(`/users/${u.id}/avatar`);
      if (disposed || searchUserId !== u.id) return;
      if (profileAvatarUrl) URL.revokeObjectURL(profileAvatarUrl);
      profileAvatarUrl = URL.createObjectURL(blob);
      u.avatarObjectUrl = profileAvatarUrl;
      searchResult = foundUserMarkup(u);
      const out = $('#fres', root);
      if (out) out.innerHTML = searchResult;
    } catch (error) { toast(error.message); }
  }

  function draw() {
    const keep = $('#friend-search', root) ? $('#friend-search', root).value : '';
    root.innerHTML = `<div class="social-page">
      <header class="social-intro"><h1>Friends</h1><p>Find your people and pick up where you left off.</p></header>
      <section class="person friend-finder" aria-labelledby="finder-title">
        <h2 id="finder-title">Find someone new</h2><p class="sub">Search by exact username to send a friend request.</p>
        <form id="friend-search-form" class="friend-search-form">
          <label for="fq">Username</label><div class="row"><input id="fq" name="username" placeholder="e.g. alex" autocapitalize="none" autocomplete="off" spellcheck="false">
          <button class="go" type="button" data-act="find">Search</button></div>
        </form><div id="fres" aria-live="polite">${searchResult}</div>
      </section>
      ${reqs.incoming.length ? `<section class="social-section" aria-labelledby="requests-title"><div class="social-section-head"><h2 id="requests-title">Friend requests</h2><span class="social-count">${reqs.incoming.length}</span></div>${reqs.incoming.map(r => `<article class="p request-card"><div class="person-main">${avatar(r.user.name)}<div class="grow"><div class="t">${esc(r.user.name)}</div><div class="meta">@${esc(r.user.username)} wants to connect</div></div></div>
        <div class="act"><button class="keep" data-act="accept" data-id="${r.id}">Accept request</button><button data-act="decline" data-id="${r.id}">Decline</button></div></article>`).join('')}</section>` : ''}
      ${reqs.outgoing.length ? `<section class="social-section" aria-labelledby="sent-title"><div class="social-section-head"><h2 id="sent-title">Sent requests</h2><span class="social-count">${reqs.outgoing.length}</span></div>${reqs.outgoing.map(r => `<article class="p request-card"><div class="person-main">${avatar(r.user.name)}<div class="grow"><div class="t">${esc(r.user.name)}</div><div class="meta">@${esc(r.user.username)}</div></div><span class="pill gray">Waiting</span></div>
        <div class="act"><button data-act="decline" data-id="${r.id}">Cancel request</button></div></article>`).join('')}</section>` : ''}
      <section class="social-section" aria-labelledby="friends-title">
        <div class="social-section-head"><div><h2 id="friends-title">Your friends</h2><p class="sub">Jump into a conversation anytime.</p></div><span id="friend-count" class="social-count"></span></div>
        <label class="sr-only" for="friend-search">Search friends</label>
        <input id="friend-search" type="search" placeholder="Search friends by name, username, or status" autocomplete="off" aria-controls="friend-list" value="${attr(keep)}">
        <div id="friend-list" class="social-grid" aria-live="polite"></div>
      </section>
    </div>`;
    renderFriends();
  }

  function renderFriends() {
    const list = $('#friend-list', root);
    if (!list) return;
    const matches = filterAndSortPeople(friends, $('#friend-search', root).value);
    $('#friend-count', root).textContent = String(matches.length);
    if (loading) {
      list.innerHTML = '<div class="empty">Loading your friends\u2026</div>';
    } else if (loadError) {
      list.innerHTML = `<div class="empty" role="alert">Couldn\u2019t load your friends. ${esc(loadError)}</div>`;
    } else if (!friends.length) {
      list.innerHTML = '<div class="empty"><b>Your circle starts here</b><br>Search a username above to add your first friend.</div>';
    } else if (!matches.length) {
      list.innerHTML = '<div class="empty">No friends match that search. Try another name or username.</div>';
    } else {
      list.innerHTML = matches.map(friendCardMarkup).join('');
    }
  }

  async function load() {
    loadError = '';
    try { [friends, reqs] = await Promise.all([api('/friends'), api('/friends/requests')]); }
    catch (e) { loadError = e.message; throw e; }
    finally { loading = false; draw(); }
  }

  actions(root, async (act, b) => {
    const id = b.dataset.id;
    if (act === 'open-chat') { ctx.bus.emit('open-chat', { friendship_id: Number(id) }); return; }
    if (act === 'find') {
      const name = $('#fq', root).value.trim().toLowerCase(), out = $('#fres', root);
      if (!name) { searchResult = '<p class="note">Enter a username to search.</p>'; out.innerHTML = searchResult; return; }
      if (profileAvatarUrl) URL.revokeObjectURL(profileAvatarUrl);
      profileAvatarUrl = null;
      searchUserId = null;
      searchFollowListHtml = '';
      out.innerHTML = '<p class="note" role="status">Searching\u2026</p>';
      try {
        const u = await api(`/users/search?username=${encodeURIComponent(name)}`);
        searchResult = foundUserMarkup(u);
        loadProfileAvatar(u);
      } catch (e) { searchResult = `<p class="note" role="status">${esc(e.message)}</p>`; }
      out.innerHTML = searchResult;
      return;
    }
    if (act === 'follow') {
      if (b.dataset.following === 'true') await api(`/users/${id}/follow`, { method: 'DELETE' });
      else await api(`/users/${id}/follow`, { method: 'POST' });
      const username = $('#fq', root).value.trim().toLowerCase();
      const profile = await api(`/users/search?username=${encodeURIComponent(username)}`);
      searchResult = foundUserMarkup(profile);
      $('#fres', root).innerHTML = searchResult;
      return;
    }
    if (act === 'show-user-follow-list') {
      const kind = b.dataset.kind;
      const users = await api(`/users/${id}/${kind}`);
      searchUserId = Number(id);
      searchFollowListHtml = users.length
        ? `<ul>${users.map(person => `<li>${avatar(person.name, 28)}<span>${esc(person.name)} <span class="meta">@${esc(person.username)}</span></span></li>`).join('')}</ul>`
        : '<p class="meta">No people to show yet.</p>';
      const username = $('#fq', root).value.trim().toLowerCase();
      const profile = await api(`/users/search?username=${encodeURIComponent(username)}`);
      searchResult = foundUserMarkup(profile);
      $('#fres', root).innerHTML = searchResult;
      return;
    }
    if (act === 'add') { await api('/friends/requests', { method: 'POST', body: { username: b.dataset.name } }); searchResult = '<p class="note" role="status">Friend request sent.</p>'; $('#fres', root).innerHTML = searchResult; return; }
    if (act === 'accept') { await api(`/friends/requests/${id}/accept`, { method: 'POST' }); return load(); }
    if (act === 'decline') { await api(`/friends/requests/${id}`, { method: 'DELETE' }); return load(); }
    if (act === 'unfriend') { if (!confirmTap(b)) return; await api(`/friends/${id}`, { method: 'DELETE' }); return load(); }
    if (act === 'block') { if (!confirmTap(b, 'Tap again to block')) return; await api('/blocks', { method: 'POST', body: { user_id: +id } }); return load(); }
    if (act === 'report') { await api('/reports', { method: 'POST', body: { kind: 'user', target_id: +id } }); b.textContent = 'Reported'; }
  });

  root.addEventListener('click', e => {
    const card = e.target.closest('.friend-card[data-chat-id]');
    if (!card || !root.contains(card) || e.target.closest('button')) return;
    ctx.bus.emit('open-chat', { friendship_id: Number(card.dataset.chatId) });
  });

  root.addEventListener('input', e => { if (e.target.id === 'friend-search') renderFriends(); });
  root.addEventListener('submit', e => {
    if (e.target.id !== 'friend-search-form') return;
    e.preventDefault();
    root.querySelector('[data-act="find"]')?.click();
  });
  draw();
  load().catch(e => { toast(e.message); });
  return () => {
    disposed = true;
    if (profileAvatarUrl) URL.revokeObjectURL(profileAvatarUrl);
  };
}

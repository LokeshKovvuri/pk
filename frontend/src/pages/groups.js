import { api } from '../api.js';
import { $, actions, confirmTap, esc, toast } from '../ui.js';

export function mount(root, ctx) {
  let groups = [], invites = [], friends = [], selected = null, loading = true, loadError = '';

  function draw() {
    const detail = selected && selected.members
      ? `<section class="p community-detail" aria-labelledby="community-detail-title">
        <button class="back-link" type="button" data-act="close-group"><span aria-hidden="true">←</span> All communities</button>
        <div class="rl"><b id="community-detail-title">${esc(selected.name)}</b><span>${selected.member_count} members</span></div>
        <p class="meta">Promises shared to this private group are visible to accepted members only.</p>
        ${selected.members.map(m => `<div class="rl"><span>${esc(m.user.name)}${m.user.id === selected.owner_id ? ' · owner' : ''}</span>
          ${selected.owner_id === ctx.user.id && m.user.id !== selected.owner_id ? `<button data-act="remove-member" data-id="${m.user.id}">Remove</button>` : ''}</div>`).join('')}
        ${selected.owner_id === ctx.user.id && friends.length ? `<label for="invite-user">Invite a friend</label><div class="row"><select id="invite-user">${friends.map(f => `<option value="${f.user.id}">${esc(f.user.name)} (@${esc(f.user.username)})</option>`).join('')}</select><button class="go" data-act="invite">Invite</button></div>` : ''}
        ${selected.owner_id === ctx.user.id ? '<button class="wide del" data-act="delete-group">Delete group</button>' : `<button class="wide" data-act="leave">Leave group</button>`}</section>`
      : '';
    root.innerHTML = `<div class="community-page" aria-busy="${loading}">
      <header class="social-intro"><p class="chat-eyebrow">Together, on purpose</p><h1>Communities</h1><p>Share promises privately with people you trust.</p></header>
      ${loadError ? `<div class="feed-error" role="alert"><span>${esc(loadError)}</span><button type="button" data-act="retry">Try again</button></div>` : ''}
      <section class="p community-create" aria-labelledby="community-create-title">
        <div class="community-section-heading"><div><h2 id="community-create-title">Start a private group</h2><p>Invite friends to keep each other accountable.</p></div><span aria-hidden="true">＋</span></div>
        <label class="sr-only" for="group-name">Group name</label>
        <div class="row"><input id="group-name" maxlength="60" placeholder="Give your group a name"><button class="go" data-act="create">Create</button></div>
      </section>
      ${invites.length ? `<section class="community-section" aria-labelledby="community-invites-title"><div class="community-section-heading"><h2 id="community-invites-title">Invitations</h2><span class="social-count">${invites.length}</span></div>${invites.map(i => `<article class="p community-invite"><div class="t">${esc(i.group.name)}</div><div class="meta">Invited by ${esc(i.invited_by.name)}</div>
        <div class="act"><button class="keep" data-act="accept" data-id="${i.id}">Accept</button><button data-act="decline" data-id="${i.id}">Decline</button></div></article>`).join('')}</section>` : ''}
      <section class="community-section" aria-labelledby="community-groups-title">
        <div class="community-section-heading"><div><h2 id="community-groups-title">Your communities</h2><p>Private spaces for shared promises.</p></div>${groups.length ? `<span class="social-count">${groups.length}</span>` : ''}</div>
        ${loading && !groups.length ? '<div class="empty" role="status">Loading your communities…</div>' : groups.length
          ? `<div class="community-group-list">${groups.map(g => `<button class="community-group-button ${selected && selected.id === g.id ? 'on' : ''}" type="button" data-act="open" data-id="${g.id}" aria-pressed="${Boolean(selected && selected.id === g.id)}"><span class="community-group-mark" aria-hidden="true">${esc(g.name.trim()[0] || '•').toUpperCase()}</span><span class="grow"><b>${esc(g.name)}</b><small>${g.member_count} members</small></span><span aria-hidden="true">→</span></button>`).join('')}</div>`
          : '<div class="empty">Your communities will appear here. Create one to share accountability with friends.</div>'}
      </section>
      ${detail}
    </div>`;
  }

  async function load() {
    loading = true;
    loadError = '';
    draw();
    try {
      [groups, invites, friends] = await Promise.all([api('/groups'), api('/groups/invitations'), api('/friends')]);
      if (selected) selected = await api(`/groups/${selected.id}`);
    } catch {
      loadError = 'Could not load your communities. Check your connection and try again.';
      if (selected && !groups.some(group => group.id === selected.id)) selected = null;
    } finally {
      loading = false;
      draw();
    }
  }

  actions(root, async (act, button) => {
    const id = +button.dataset.id;
    if (act === 'retry') return load();
    if (act === 'close-group') { selected = null; return draw(); }
    if (act === 'create') {
      const name = $('#group-name', root).value.trim();
      if (!name) return toast('Name the group first.');
      await api('/groups', { method: 'POST', body: { name } });
      return load();
    }
    if (act === 'open') { selected = await api(`/groups/${id}`); return draw(); }
    if (act === 'accept' || act === 'decline') {
      await api(`/groups/invitations/${id}/${act}`, { method: 'POST' });
      return load();
    }
    if (act === 'invite') {
      await api(`/groups/${selected.id}/members`, { method: 'POST', body: { user_id: +$('#invite-user', root).value } });
      toast('Invitation sent');
      return load();
    }
    if (act === 'remove-member' || act === 'leave') {
      const member = act === 'leave' ? ctx.user.id : id;
      if (!confirmTap(button, 'Tap again to confirm')) return;
      await api(`/groups/${selected.id}/members/${member}`, { method: 'DELETE' });
      selected = null;
      return load();
    }
    if (act === 'delete-group') {
      if (!confirmTap(button, 'Tap again to delete')) return;
      await api(`/groups/${selected.id}`, { method: 'DELETE' });
      selected = null;
      return load();
    }
  });

  draw();
  load();
}

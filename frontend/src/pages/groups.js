import { api } from '../api.js';
import { $, actions, confirmTap, esc, toast } from '../ui.js';

export function mount(root, ctx) {
  let groups = [], invites = [], friends = [], selected = null;

  function draw() {
    const detail = selected && selected.members
      ? `<div class="p"><div class="rl"><b>${esc(selected.name)}</b><span>${selected.member_count} members</span></div>
        <div class="meta">Promises shared to this private group are visible to accepted members only.</div>
        ${selected.members.map(m => `<div class="rl"><span>${esc(m.user.name)}${m.user.id === selected.owner_id ? ' \u00b7 owner' : ''}</span>
          ${selected.owner_id === ctx.user.id && m.user.id !== selected.owner_id ? `<button data-act="remove-member" data-id="${m.user.id}">Remove</button>` : ''}</div>`).join('')}
        ${selected.owner_id === ctx.user.id && friends.length ? `<label for="invite-user">Invite a friend</label><div class="row"><select id="invite-user">${friends.map(f => `<option value="${f.user.id}">${esc(f.user.name)} (@${esc(f.user.username)})</option>`).join('')}</select><button class="go" data-act="invite">Invite</button></div>` : ''}
        ${selected.owner_id === ctx.user.id ? '<button class="wide del" data-act="delete-group">Delete group</button>' : `<button class="wide" data-act="leave">Leave group</button>`}</div>`
      : '';
    root.innerHTML = `<div class="p"><label for="group-name">Create a private group</label><div class="row"><input id="group-name" maxlength="60" placeholder="Weekend accountability"><button class="go" data-act="create">Create</button></div></div>
      ${invites.length ? `<div class="group">Invitations</div>${invites.map(i => `<div class="p"><div class="t">${esc(i.group.name)}</div><div class="meta">Invited by ${esc(i.invited_by.name)}</div>
        <div class="act"><button class="keep" data-act="accept" data-id="${i.id}">Accept</button><button data-act="decline" data-id="${i.id}">Decline</button></div></div>`).join('')}` : ''}
      <div class="group">Your groups</div>${groups.length ? groups.map(g => `<button class="wide" data-act="open" data-id="${g.id}">${esc(g.name)} \u00b7 ${g.member_count} members</button>`).join('') : '<div class="empty">Create a group to share accountability with friends.</div>'}
      ${detail}`;
  }

  async function load() {
    [groups, invites, friends] = await Promise.all([api('/groups'), api('/groups/invitations'), api('/friends')]);
    if (selected) {
      try { selected = await api(`/groups/${selected.id}`); }
      catch { selected = null; }
    }
    draw();
  }

  actions(root, async (act, button) => {
    const id = +button.dataset.id;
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

  load().catch(error => toast(error.message));
}

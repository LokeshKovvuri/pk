import * as chats from './chats.js';
import * as groups from './groups.js';
import * as shared from './shared.js';
import * as friends from './friends.js';

const SUBS = { chats, groups, shared, friends };
let sub = 'chats'; // remembered while the app is open

export function mount(root, ctx) {
  root.innerHTML = `<div class="seg"><button data-s="chats">Chats</button><button data-s="groups">Groups</button><button data-s="shared">Shared</button><button data-s="friends">Friends</button></div><div id="hubbody"></div>`;
  let cleanup;
  function show(s, friendshipId = null, incomingCallInvite = null) {
    cleanup && cleanup();
    sub = s;
    root.querySelectorAll('.seg button').forEach(b => b.classList.toggle('on', b.dataset.s === s));
    const body = document.createElement('div');   // fresh element: no stale listeners from the previous sub-page
    body.id = 'hubbody';
    root.querySelector('#hubbody').replaceWith(body);
    cleanup = SUBS[s].mount(body, { ...ctx, friendshipId, incomingCallInvite });
  }
  root.querySelector('.seg').addEventListener('click', e => { const b = e.target.closest('button'); if (b) show(b.dataset.s); });
  const offOpenChat = ctx.bus.on('open-chat', ({ friendship_id }) => {
    if (Number.isInteger(friendship_id)) show('chats', friendship_id);
  });
  const offOpenFriends = ctx.bus.on('open-friends', () => show('friends'));
  const offCallInvite = ctx.bus.on('call_invite', event => {
    if (sub !== 'chats') show('chats', null, event);
  });
  const incomingCallInvite = ctx.takeIncomingCallInvite();
  if (incomingCallInvite) show('chats', null, incomingCallInvite);
  else show(sub);
  return () => { cleanup && cleanup(); offOpenChat(); offOpenFriends(); offCallInvite(); };
}

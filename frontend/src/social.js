import { attr, avatar, esc } from './ui.js';

function normalize(value) {
  return String(value || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLocaleLowerCase();
}

export function filterAndSortPeople(people, query = '') {
  const search = normalize(query.trim());
  return people
    .filter(({ user }) => !search || [user.name, user.username, user.status].some(value => normalize(value).includes(search)))
    .slice()
    .sort((a, b) => a.user.name.localeCompare(b.user.name, undefined, { sensitivity: 'base' }) ||
      a.user.username.localeCompare(b.user.username, undefined, { sensitivity: 'base' }));
}

function statusMarkup(status) {
  return status ? `<span class="friend-status"><span class="status-label">Status</span>${esc(status)}</span>` : '';
}

export function friendCardMarkup(friend) {
  const { friendship_id: id, user } = friend;
  return `<article class="p friend-card" data-chat-id="${id}">
    <div class="person-main">${avatar(user.name, 48, user.avatarObjectUrl)}<button class="friend-open" data-act="open-chat" data-id="${id}" aria-label="Open chat with ${attr(user.name)}">
      <span class="grow"><span class="t">${esc(user.name)}</span><span class="meta">@${esc(user.username)}</span>${statusMarkup(user.status)}</span>
    </button></div>
    <div class="act"><button data-act="unfriend" data-id="${id}">Unfriend</button><button class="del" data-act="block" data-id="${user.id}">Block</button>
      <button class="del" data-act="report" data-id="${user.id}">Report</button></div>
  </article>`;
}

export function chatFriendCardMarkup(friend) {
  const { friendship_id: id, user } = friend;
  return `<article class="p friend-card chat-friend-card" data-chat-id="${id}" role="button" tabindex="0" aria-label="Open chat with ${attr(user.name)}">
    <div class="person-main">${avatar(user.name, 48, user.avatarObjectUrl)}<div class="grow"><div class="t">${esc(user.name)}</div><div class="meta">@${esc(user.username)}</div>${statusMarkup(user.status)}</div></div>
  </article>`;
}

// REST backfill and live WebSocket events may arrive in either order.
export function mergeMessages(existing, incoming) {
  const merged = new Map(existing.map(message => [message.id, message]));
  for (const message of incoming) merged.set(message.id, message);
  return [...merged.values()].sort((a, b) => a.id - b.id);
}

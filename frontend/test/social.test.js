import test from 'node:test';
import assert from 'node:assert/strict';
import { chatFriendCardMarkup, filterAndSortPeople, friendCardMarkup } from '../src/social.js';

const people = [
  { friendship_id: 3, user: { name: 'Zoe Park', username: 'zoe', status: 'Traveling' } },
  { friendship_id: 1, user: { name: 'Álex Rivera', username: 'alex_r', status: '' } },
  { friendship_id: 2, user: { name: 'Alex Kim', username: 'alexk', status: 'At work' } }
];

test('friend search matches names, usernames, and statuses without case or accent sensitivity', () => {
  assert.deepEqual(filterAndSortPeople(people, 'ALEX').map(person => person.friendship_id), [2, 1]);
  assert.deepEqual(filterAndSortPeople(people, 'TRAVEL').map(person => person.friendship_id), [3]);
});

test('friend results are alphabetized without mutating the source list', () => {
  assert.deepEqual(filterAndSortPeople(people).map(person => person.friendship_id), [2, 1, 3]);
  assert.deepEqual(people.map(person => person.friendship_id), [3, 1, 2]);
  assert.deepEqual(filterAndSortPeople(people, 'not here'), []);
});

test('friend cards use the friend identity as an accessible chat action and retain account actions', () => {
  const originalDocument = globalThis.document;
  globalThis.document = { createElement: () => ({ set textContent(value) { this.innerHTML = String(value); } }) };
  try {
    const markup = friendCardMarkup({
      friendship_id: 7,
      user: { id: 9, name: 'Alex Kim', username: 'alexk', status: 'At work' }
    });
    assert.match(markup, /data-chat-id="7"/);
    assert.match(markup, /<button[^>]+data-act="open-chat"[^>]+aria-label="Open chat with Alex Kim"/);
    assert.match(markup, /<span class="status-label">Status<\/span>At work/);
    assert.doesNotMatch(markup, /status-dot/);
    assert.doesNotMatch(markup, />Message</);
    assert.match(markup, /data-act="unfriend"/);
    assert.match(markup, /data-act="block"/);
    assert.match(markup, /data-act="report"/);
  } finally {
    if (originalDocument === undefined) delete globalThis.document;
    else globalThis.document = originalDocument;
  }
});

test('chat friend rows open chats without a Message button and are keyboard-accessible', () => {
  const originalDocument = globalThis.document;
  globalThis.document = { createElement: () => ({ set textContent(value) { this.innerHTML = String(value); } }) };
  try {
    const markup = chatFriendCardMarkup({
      friendship_id: 7,
      user: { id: 9, name: 'Alex Kim', username: 'alexk', status: 'At work' }
    });
    assert.match(markup, /data-chat-id="7"/);
    assert.match(markup, /role="button" tabindex="0" aria-label="Open chat with Alex Kim"/);
    assert.match(markup, /aria-current="false"/);
    assert.match(markup, /<span class="status-label">Status<\/span>At work/);
    assert.doesNotMatch(markup, /status-dot/);
    assert.match(markup, />Alex Kim</);
    assert.doesNotMatch(markup, />Message</);
    assert.doesNotMatch(markup, /<button/);
  } finally {
    if (originalDocument === undefined) delete globalThis.document;
    else globalThis.document = originalDocument;
  }
});

test('selected conversations are exposed to assistive technology', () => {
  const originalDocument = globalThis.document;
  globalThis.document = { createElement: () => ({ set textContent(value) { this.innerHTML = String(value); } }) };
  try {
    const markup = chatFriendCardMarkup({
      friendship_id: 7,
      user: { id: 9, name: 'Alex Kim', username: 'alexk', status: '' }
    }, true);
    assert.match(markup, /aria-current="true"/);
  } finally {
    if (originalDocument === undefined) delete globalThis.document;
    else globalThis.document = originalDocument;
  }
});

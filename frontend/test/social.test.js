import test from 'node:test';
import assert from 'node:assert/strict';
import { filterAndSortPeople } from '../src/social.js';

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

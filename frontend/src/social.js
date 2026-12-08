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

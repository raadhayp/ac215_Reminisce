/** Picker labels: a family name shared by several families gets its focal person, then its id. */
export function familyLabels(families) {
  const byName = {};
  for (const f of families) byName[f.name] = (byName[f.name] || 0) + 1;
  const withPerson = (f) =>
    byName[f.name] > 1 ? `${f.name} (${f.focal_person})` : f.name;
  const byLabel = {};
  for (const f of families)
    byLabel[withPerson(f)] = (byLabel[withPerson(f)] || 0) + 1;
  return Object.fromEntries(
    families.map((f) => [
      f.id,
      byLabel[withPerson(f)] > 1 ? `${withPerson(f)} · ${f.id}` : withPerson(f),
    ]),
  );
}

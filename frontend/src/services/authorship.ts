/**
 * Who archived or deleted something. Records written before user accounts (feature 012) only hold the old
 * shared login's name, so they are flagged as legacy. Report snapshots older than the flag count as legacy too.
 */
export function authorLabel(name: string | null | undefined, legacy: boolean | undefined): string {
  if (!name) return '—';
  return legacy === false ? name : `${name} (legado)`;
}

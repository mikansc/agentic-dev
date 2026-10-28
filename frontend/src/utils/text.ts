/** Case- and accent-insensitive form used by the in-memory searches. */
export const normalize = (s: string) => s.normalize('NFD').replace(/\p{Diacritic}/gu, '').toLowerCase();

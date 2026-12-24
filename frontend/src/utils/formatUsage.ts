/** Number formats of the usage dashboard (feature 020): USD in pt-BR and compact token counts. */

const usd = new Intl.NumberFormat('pt-BR', { style: 'currency', currency: 'USD' });
const compact = new Intl.NumberFormat('pt-BR', { notation: 'compact', maximumFractionDigits: 2 });

// Intl separates the symbol with a no-break space; plain spaces keep text matching simple.
const plain = (text: string) => text.replace(/[  ]/g, ' ');

/** `US$ 12,84`; tiny positive values read `< US$ 0,01`; unknown cost is `—`. */
export function formatUsd(value: number | null | undefined): string {
  if (value === null || value === undefined) return '—';
  if (value > 0 && value < 0.01) return `< ${plain(usd.format(0.01))}`;
  return plain(usd.format(value));
}

/** `9,87 mi`, `9,8 mil`, `950`. */
export function formatTokens(value: number): string {
  return plain(compact.format(value));
}

/** Tokens of one origin: `—` when the group has no call that says it (never a zero it did not measure). */
export function formatOriginTokens(tokens: { total: number } | null | undefined): string {
  return tokens ? formatTokens(tokens.total) : '—';
}

/** The four counters of a token total, for the `title` of a cell. */
export function tokenBreakdown(tokens: { input: number; output: number; cache_read: number; cache_write: number }): string {
  return `input ${tokens.input} · output ${tokens.output} · cache read ${tokens.cache_read} · cache write ${tokens.cache_write}`;
}

/** `45 s`, `2 min 5 s`. */
export function formatDuration(ms: number | null | undefined): string {
  if (ms === null || ms === undefined) return '—';
  const seconds = Math.round(ms / 1000);
  if (seconds < 60) return `${seconds} s`;
  const rest = seconds % 60;
  return rest ? `${Math.floor(seconds / 60)} min ${rest} s` : `${seconds / 60} min`;
}

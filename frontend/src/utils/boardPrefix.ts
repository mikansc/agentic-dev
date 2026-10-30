/** Board prefixes (feature 026, research R7): mirror of backend app/services/board_prefix.py. */

export const PREFIX_MIN = 2;
export const PREFIX_MAX = 10;
const FALLBACK_PREFIX = 'KB';
const LETTERS = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ';

/** Upper-cased, letters A-Z only: what the prefix field keeps while the user types. */
export function normalizePrefix(raw: string): string {
  return raw
    .toUpperCase()
    .replace(/[^A-Z]/g, '')
    .slice(0, PREFIX_MAX);
}

export function isValidPrefix(prefix: string): boolean {
  return new RegExp(`^[A-Z]{${PREFIX_MIN},${PREFIX_MAX}}$`).test(prefix);
}

function words(name: string): string[] {
  const ascii = name.normalize('NFKD').replace(/[^\x00-\x7F]/g, '').toUpperCase();
  return ascii.match(/[A-Z]+/g) ?? [];
}

const fit = (base: string, suffix: string) => base.slice(0, PREFIX_MAX - suffix.length) + suffix;

function* candidates(name: string): Generator<string> {
  const ws = words(name);
  const letters = ws.join('');
  let base = ws.map((w) => w[0]).join('');
  if (base.length < PREFIX_MIN) base = letters.slice(0, PREFIX_MIN);
  if (base.length < PREFIX_MIN) base = FALLBACK_PREFIX;
  base = base.slice(0, PREFIX_MAX);
  yield base;
  for (const letter of letters) yield fit(base, letter);
  for (const letter of LETTERS) yield fit(base, letter);
  for (const first of LETTERS) for (const second of LETTERS) yield fit(base, first + second);
}

/** Initials of the words of `name` (agentic-dev → AD), adjusted until it is not in `taken`. */
export function suggestPrefix(name: string, taken: Iterable<string> = []): string {
  const used = new Set(taken);
  for (const candidate of candidates(name)) if (!used.has(candidate)) return candidate;
  return FALLBACK_PREFIX;
}

import limitsSource from '../../../../contracts/context-limits.json?raw';

/** Ceilings of the context manifest, read from the contract the backend validates against (epic 04edd5a0, D2). */
export interface ContextLimits {
  maxCharsMin: number;
  maxCharsMax: number;
  maxCharsDefault: number;
  maxCount: number;
  keyMinLength: number;
  keyMaxLength: number;
  keyPattern: RegExp;
  extrasTotalMaxChars: number;
}

interface RawLimits {
  extra: {
    max_chars: { min: number; max: number; default: number };
    max_count: number;
    key: { min_length: number; max_length: number; pattern: string };
  };
  delivery: { extras_total_max_chars: number };
}

export function parseContextLimits(source: string): ContextLimits {
  const raw = JSON.parse(source) as RawLimits;
  return {
    maxCharsMin: raw.extra.max_chars.min,
    maxCharsMax: raw.extra.max_chars.max,
    maxCharsDefault: raw.extra.max_chars.default,
    maxCount: raw.extra.max_count,
    keyMinLength: raw.extra.key.min_length,
    keyMaxLength: raw.extra.key.max_length,
    keyPattern: new RegExp(raw.extra.key.pattern),
    extrasTotalMaxChars: raw.delivery.extras_total_max_chars,
  };
}

export const contextLimits = parseContextLimits(limitsSource);

/** Longest description of an extra and most subscribed extras (backend `EXTRA_DESCRIPTION_MAX`, `READ_EXTRAS_MAX`). */
export const EXTRA_DESCRIPTION_MAX = 200;
export const READ_EXTRAS_MAX = 32;

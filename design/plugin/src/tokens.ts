import type { TokenType } from '@penpot/plugin-types';
import type { DtcgToken, TokensFile } from './types';

const SET_TYPE: Record<string, TokenType> = {
  color: 'color',
  radius: 'borderRadius',
  space: 'spacing',
  fontSize: 'fontSizes',
  font: 'fontFamilies',
  shadow: 'shadow',
  zIndex: 'number',
  chart: 'color',
  breakpoint: 'dimension',
};

const DTCG_TYPE: Record<string, TokenType> = {
  color: 'color',
  dimension: 'dimension',
  fontFamily: 'fontFamilies',
  fontWeight: 'fontWeights',
  number: 'number',
  shadow: 'shadow',
  typography: 'typography',
};

function toValue(token: DtcgToken): string {
  const value = token.$value;
  if (typeof value === 'string') return value;
  if (typeof value === 'number') return String(value);
  if (value && typeof value === 'object' && 'offsetX' in (value as Record<string, unknown>)) {
    const shadow = value as { offsetX: number; offsetY: number; blur: number; spread: number; color: string };
    return `${shadow.offsetX} ${shadow.offsetY} ${shadow.blur} ${shadow.spread} ${shadow.color}`;
  }
  return JSON.stringify(value);
}

function normalizeColor(value: string): string {
  const match = value.trim().match(/^rgba?\(\s*([\d.]+)\s*,\s*([\d.]+)\s*,\s*([\d.]+)\s*(?:,\s*([\d.]+)\s*)?\)$/i);
  if (!match) return value.trim();
  const channel = (raw: string) => Math.round(Number(raw)).toString(16).padStart(2, '0');
  const alpha = match[4] !== undefined ? Math.round(Number(match[4]) * 255).toString(16).padStart(2, '0') : undefined;
  return `#${channel(match[1])}${channel(match[2])}${channel(match[3])}${alpha ?? ''}`;
}

export function createTokens(tokens: TokensFile): { created: number; skipped: string[] } {
  const catalog = penpot.library.local.tokens;
  const skipped: string[] = [];

  if (!catalog.isEditableTokens) {
    return { created: 0, skipped: ['(o arquivo não é a própria fonte de tokens)'] };
  }

  let created = 0;
  for (const [setName, entries] of Object.entries(tokens)) {
    const fallback = SET_TYPE[setName];
    const set = catalog.addSet({ name: setName, active: true });
    for (const [name, token] of Object.entries(entries)) {
      const type = SET_TYPE[setName] ?? (token.$type ? DTCG_TYPE[token.$type] : undefined) ?? fallback;
      if (!type) {
        skipped.push(`${name} (${token.$type ?? 'sem tipo'})`);
        continue;
      }
      try {
        const raw = toValue(token);
        const value =
          type === 'fontFamilies'
            ? raw.split(',')[0].trim().replace(/^['"]|['"]$/g, '')
            : type === 'color'
              ? normalizeColor(raw)
              : raw;
        set.addToken({ type, name, value });
        created += 1;
      } catch (error) {
        console.warn(`[design-system] token ${name} não criado`, error);
        skipped.push(name);
      }
    }
  }

  return { created, skipped };
}

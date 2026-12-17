#!/usr/bin/env node
import { readFileSync, writeFileSync, mkdirSync } from 'node:fs';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const root = join(here, '..', '..');
const themePath = join(root, 'frontend', 'src', 'styles', 'theme.ts');
const outDir = join(here, '..', 'out');

function loadTheme() {
  const src = readFileSync(themePath, 'utf8');
  const breakpoints = src.match(/const breakpoints = (\{[\s\S]*?\}) as const;/);
  const theme = src.match(/export const theme = (\{[\s\S]*?\n\}) as const;/);
  if (!breakpoints || !theme) throw new Error('Não foi possível extrair breakpoints/theme de theme.ts');
  const fn = new Function(
    `const breakpoints = ${breakpoints[1]}; const theme = ${theme[1].replace('(n: number)', '(n)')}; return { breakpoints, theme };`,
  );
  return fn();
}

const { breakpoints, theme } = loadTheme();

const SPACE_STEPS = [0, 0.25, 0.5, 0.75, 1, 1.25, 1.5, 2, 2.5, 3, 4, 5, 6, 8];
const spaceName = (n) => `space.${String(n).replace('.', '_')}`;
const dim = (px) => ({ $value: `${px}px`, $type: 'dimension' });
const color = (value) => ({ $value: value, $type: 'color' });
const number = (value) => ({ $value: value, $type: 'number' });

function parseShadow(value) {
  const m = value.match(/^(-?[\d.]+)px\s+(-?[\d.]+)px\s+(-?[\d.]+)px\s+(.+)$/);
  if (!m) return { $value: value, $type: 'string' };
  return {
    $type: 'shadow',
    $value: { color: m[4], offsetX: Number(m[1]), offsetY: Number(m[2]), blur: Number(m[3]), spread: 0 },
  };
}

const sets = {
  color: {},
  radius: {},
  space: {},
  fontSize: {},
  font: {},
  shadow: {},
  transition: {},
  zIndex: {},
  chart: {},
  breakpoint: {},
};

for (const [key, value] of Object.entries(theme.colors)) {
  if (key === 'cardType') continue;
  sets.color[`color.${key}`] = color(value);
}
for (const [type, pair] of Object.entries(theme.colors.cardType)) {
  sets.color[`color.cardType.${type}.text`] = color(pair.text);
  sets.color[`color.cardType.${type}.background`] = color(pair.background);
}

for (const [key, value] of Object.entries(theme.radii)) sets.radius[`radius.${key}`] = dim(parseFloat(value));
for (const step of SPACE_STEPS) sets.space[spaceName(step)] = dim(step * 4);
for (const [key, value] of Object.entries(theme.fontSize)) sets.fontSize[`fontSize.${key}`] = dim(parseFloat(value));
sets.font['font.body'] = { $value: theme.font.body, $type: 'fontFamily' };
sets.font['font.mono'] = { $value: theme.font.mono, $type: 'fontFamily' };
sets.shadow['shadow.overlay'] = parseShadow(theme.shadow);
sets.transition['transition.fast'] = { $value: theme.transition.fast, $type: 'string' };
for (const [key, value] of Object.entries(theme.zIndex)) sets.zIndex[`zIndex.${key}`] = number(value);
theme.chart.series.forEach((value, index) => (sets.chart[`chart.series.${index}`] = color(value)));
sets.chart['chart.other'] = color(theme.chart.other);
for (const [key, value] of Object.entries(breakpoints)) sets.breakpoint[`breakpoint.${key}`] = dim(value);

mkdirSync(outDir, { recursive: true });
const outFile = join(outDir, 'tokens.json');
writeFileSync(outFile, JSON.stringify(sets, null, 2) + '\n');

const count = Object.values(sets).reduce((n, set) => n + Object.keys(set).length, 0);
console.log(`✓ ${count} tokens em ${Object.keys(sets).length} sets → ${outFile}`);

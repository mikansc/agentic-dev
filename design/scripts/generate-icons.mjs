#!/usr/bin/env node
import { readFileSync, writeFileSync, mkdirSync, readdirSync, statSync } from 'node:fs';
import { join, dirname } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const root = join(here, '..', '..');
const srcDir = join(root, 'frontend', 'src');
const lucideDir = join(root, 'frontend', 'node_modules', 'lucide-react', 'dist', 'esm', 'icons');
const outDir = join(here, '..', 'out');

function walk(dir, acc = []) {
  for (const entry of readdirSync(dir)) {
    const full = join(dir, entry);
    if (statSync(full).isDirectory()) walk(full, acc);
    else if (/\.(ts|tsx)$/.test(entry)) acc.push(full);
  }
  return acc;
}

function collectIconNames() {
  const names = new Set();
  const importRe = /import\s*\{([^}]*)\}\s*from\s*['"]lucide-react['"]/g;
  for (const file of walk(srcDir)) {
    const text = readFileSync(file, 'utf8');
    for (const match of text.matchAll(importRe)) {
      for (const raw of match[1].split(',')) {
        const name = raw.replace(/^\s*type\s+/, '').trim();
        if (/^[A-Z][A-Za-z0-9]*$/.test(name) && name !== 'LucideIcon') names.add(name);
      }
    }
  }
  return [...names].sort();
}

function toKebab(name) {
  return name
    .replace(/([a-z0-9])([A-Z])/g, '$1-$2')
    .replace(/([A-Z]+)([A-Z][a-z])/g, '$1-$2')
    .replace(/([a-zA-Z])(\d)/g, '$1-$2')
    .toLowerCase();
}

function buildSvg(iconData) {
  const children = iconData.node
    .map(([tag, attrs]) => {
      const a = Object.entries(attrs)
        .filter(([key]) => key !== 'key')
        .map(([key, value]) => `${key}="${value}"`)
        .join(' ');
      return `<${tag} ${a}/>`;
    })
    .join('');
  return `<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">${children}</svg>`;
}

const names = collectIconNames();
const icons = {};
const missing = [];

for (const name of names) {
  let file = join(lucideDir, `${toKebab(name)}.mjs`);
  try {
    let mod = await import(pathToFileURL(file).href);
    let guard = 0;
    while (!mod.__iconData && guard++ < 4) {
      const target = readFileSync(file, 'utf8').match(/from\s*['"]\.\/([\w-]+)\.mjs['"]/);
      if (!target) break;
      file = join(lucideDir, `${target[1]}.mjs`);
      mod = await import(pathToFileURL(file).href);
    }
    if (!mod.__iconData) throw new Error('sem __iconData');
    icons[name] = { svg: buildSvg(mod.__iconData), viewBox: '0 0 24 24' };
  } catch {
    missing.push(name);
  }
}

mkdirSync(outDir, { recursive: true });
const outFile = join(outDir, 'icons.json');
writeFileSync(outFile, JSON.stringify({ count: Object.keys(icons).length, icons }, null, 2) + '\n');

console.log(`✓ ${Object.keys(icons).length} ícones → ${outFile}`);
if (missing.length) console.warn(`⚠ ${missing.length} não resolvidos: ${missing.join(', ')}`);

#!/usr/bin/env node
import { readFileSync, readdirSync } from 'node:fs';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

const TOKEN_RE = /^\{(color|radius|space|fontSize|font|shadow|transition|zIndex|chart|breakpoint)(\.[A-Za-z0-9_]+)+\}$/;
const COLOR_RE = /^(\{color(\.[A-Za-z0-9_]+)+\}|transparent)$/;
const NODE_TYPES = new Set(['frame', 'text', 'rect', 'icon', 'slot']);
const LAYOUT_MODES = new Set(['horizontal', 'vertical', 'none']);
const CATEGORIES = new Set(['action', 'input', 'feedback', 'layout', 'data', 'navigation', 'content', 'overlay', 'media']);

const errors = [];
const err = (file, path, msg) => errors.push(`${file}: ${path} — ${msg}`);

function checkToken(file, path, value, colorOnly = false) {
  if (typeof value !== 'string') return;
  if (value === 'transparent') return;
  const re = colorOnly ? COLOR_RE : TOKEN_RE;
  if (!re.test(value)) err(file, path, `referência de token inválida: ${JSON.stringify(value)}`);
}

function walkNode(file, path, node, axesNames) {
  if (!node || typeof node !== 'object') return err(file, path, 'nó inválido');
  if (!NODE_TYPES.has(node.type)) err(file, `${path}.type`, `tipo inválido: ${node.type}`);
  if (typeof node.name !== 'string' || !node.name) err(file, `${path}.name`, 'nome obrigatório');

  const l = node.layout;
  if (l) {
    if (l.mode && !LAYOUT_MODES.has(l.mode)) err(file, `${path}.layout.mode`, `modo inválido: ${l.mode}`);
    if (l.gap) checkToken(file, `${path}.layout.gap`, l.gap);
    if (l.padding !== undefined) {
      const pads = Array.isArray(l.padding) ? l.padding : [l.padding];
      for (const p of pads) if (typeof p === 'string') checkToken(file, `${path}.layout.padding`, p);
    }
  }

  const s = node.style;
  if (s) {
    if (s.fill) checkToken(file, `${path}.style.fill`, s.fill, true);
    if (s.radius) checkToken(file, `${path}.style.radius`, s.radius);
    if (s.shadow) checkToken(file, `${path}.style.shadow`, s.shadow);
    if (s.stroke?.color) checkToken(file, `${path}.style.stroke.color`, s.stroke.color, true);
    if (s.outline?.color) checkToken(file, `${path}.style.outline.color`, s.outline.color, true);
  }

  if (node.text?.style) {
    const t = node.text.style;
    for (const k of ['fontFamily', 'fontSize', 'color']) {
      if (t[k] !== undefined) checkToken(file, `${path}.text.style.${k}`, t[k], k === 'color');
    }
  }

  if (node.icon) {
    if (node.icon.color) checkToken(file, `${path}.icon.color`, node.icon.color, true);
    if (node.icon.size !== undefined && typeof node.icon.size === 'string') checkToken(file, `${path}.icon.size`, node.icon.size);
  }

  if (node.type === 'icon' && !node.icon?.ref && node.icon?.slot !== true) {
    err(file, path, 'nó icon precisa de "ref" ou "slot": true');
  }

  (node.children ?? []).forEach((c, i) => walkNode(file, `${path}.children[${i}]`, c, axesNames));
}

function checkPatch(file, path, patch, axesNames) {
  const s = patch.style;
  if (s) {
    if (s.fill) checkToken(file, `${path}.style.fill`, s.fill, true);
    if (s.radius) checkToken(file, `${path}.style.radius`, s.radius);
    if (s.stroke?.color) checkToken(file, `${path}.style.stroke.color`, s.stroke.color, true);
    if (s.outline?.color) checkToken(file, `${path}.style.outline.color`, s.outline.color, true);
  }
  if (patch.layout?.gap) checkToken(file, `${path}.layout.gap`, patch.layout.gap);
  if (patch.text?.style) {
    const t = patch.text.style;
    for (const k of ['fontFamily', 'fontSize', 'color']) {
      if (t[k] !== undefined) checkToken(file, `${path}.text.style.${k}`, t[k], k === 'color');
    }
  }
}

function validate(file, spec) {
  if (typeof spec.module !== 'string') err(file, 'module', 'obrigatório');
  if (!Array.isArray(spec.components) || spec.components.length === 0) err(file, 'components', 'deve ter ao menos 1');

  const names = new Set((spec.components ?? []).map((c) => c.name));

  (spec.components ?? []).forEach((c, i) => {
    const p = `components[${i}]`;
    if (!c.name) err(file, p, 'name obrigatório');
    if (typeof c.root !== 'boolean') err(file, `${p}.root`, 'root obrigatório (boolean)');
    if (c.category && !CATEGORIES.has(c.category)) err(file, `${p}.category`, `categoria inválida: ${c.category}`);

    const axes = c.axes ?? [];
    const axisByName = new Map(axes.map((a) => [a.name, a]));
    for (const [ai, a] of axes.entries()) {
      if (!a.values?.includes(a.default)) err(file, `${p}.axes[${ai}]`, `default '${a.default}' não está em values`);
    }

    if (c.root && !c.base && !c.reuse) err(file, p, 'componente raiz precisa de "base" ou "reuse"');
    if (c.reuse?.$ref && !names.has(c.reuse.$ref)) err(file, `${p}.reuse.$ref`, `ref '${c.reuse.$ref}' não existe no módulo`);

    if (c.base) walkNode(file, `${p}.base`, c.base, axisByName);

    for (const [oi, o] of (c.overrides ?? []).entries()) {
      const op = `${p}.overrides[${oi}]`;
      if (!o.when || Object.keys(o.when).length === 0) err(file, op, 'when obrigatório');
      for (const [k, v] of Object.entries(o.when ?? {})) {
        const axis = axisByName.get(k);
        if (!axis) err(file, op, `when.${k} não é um eixo declarado`);
        else if (!axis.values.includes(v)) err(file, op, `when.${k}='${v}' não é valor do eixo`);
      }
      if (!o.set) err(file, op, 'set obrigatório');
      else checkPatch(file, `${op}.set`, o.set, axisByName);
    }
  });
}

const here = dirname(fileURLToPath(import.meta.url));
const specDir = join(here, '..', 'spec');
const args = process.argv.slice(2);
const files = args.length
  ? args
  : readdirSync(specDir)
      .filter((f) => f.endsWith('.json') && f !== 'schema.json')
      .map((f) => join(specDir, f));

for (const f of files) {
  let spec;
  try {
    spec = JSON.parse(readFileSync(f, 'utf8'));
  } catch (e) {
    err(f, '', `JSON inválido: ${e.message}`);
    continue;
  }
  validate(f, spec);
}

if (errors.length) {
  console.error(`✗ ${errors.length} problema(s):\n` + errors.map((e) => '  - ' + e).join('\n'));
  process.exit(1);
}
console.log(`✓ ${files.length} arquivo(s) de spec válidos.`);

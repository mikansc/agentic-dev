import fs from 'node:fs';
import path from 'node:path';
import { parse } from '@typescript-eslint/parser';

/** @type {Map<string, { mtimeMs: number, exports: Set<string> }>} */
const cache = new Map();

const CANDIDATE_EXTENSIONS = ['.ts', '.tsx', '.js', '.jsx'];

/**
 * Resolve um import relativo a partir de um arquivo TypeScript/JavaScript.
 *
 * @param {string} fromFile
 * @param {string} specifier
 * @returns {string | null}
 */
function resolveLocalModule(fromFile, specifier) {
  if (!specifier.startsWith('.')) {
    return null;
  }

  const base = path.resolve(path.dirname(fromFile), specifier);
  const candidates = [base];

  for (const ext of CANDIDATE_EXTENSIONS) {
    candidates.push(`${base}${ext}`);
  }
  for (const ext of CANDIDATE_EXTENSIONS) {
    candidates.push(path.join(base, `index${ext}`));
  }

  for (const candidate of candidates) {
    if (fs.existsSync(candidate) && fs.statSync(candidate).isFile()) {
      return candidate;
    }
  }

  return null;
}

/**
 * Extrai nomes ligados por um Pattern (Identifier, ObjectPattern, ArrayPattern).
 *
 * @param {import('estree').Pattern} pattern
 * @param {Set<string>} target
 */
function collectPatternIdentifiers(pattern, target) {
  if (!pattern) {
    return;
  }
  if (pattern.type === 'Identifier') {
    target.add(pattern.name);
    return;
  }
  if (pattern.type === 'ObjectPattern') {
    for (const prop of pattern.properties) {
      if (prop.type === 'RestElement') {
        collectPatternIdentifiers(prop.argument, target);
      } else {
        collectPatternIdentifiers(prop.value, target);
      }
    }
    return;
  }
  if (pattern.type === 'ArrayPattern') {
    for (const elem of pattern.elements) {
      collectPatternIdentifiers(elem, target);
    }
    return;
  }
  if (pattern.type === 'AssignmentPattern') {
    collectPatternIdentifiers(pattern.left, target);
  }
}

/**
 * Coleta recursivamente todos os símbolos de valor exportados por um módulo.
 *
 * @param {string} filePath
 * @param {Set<string>} collected
 * @param {Set<string>} visited
 */
function collectExportsFromFile(filePath, collected, visited) {
  const absPath = path.resolve(filePath);
  if (visited.has(absPath) || !fs.existsSync(absPath)) {
    return;
  }
  visited.add(absPath);

  const source = fs.readFileSync(absPath, 'utf8');
  const ast = parse(source, {
    ecmaVersion: 'latest',
    sourceType: 'module',
    ecmaFeatures: { jsx: true },
  });

  for (const node of ast.body) {
    if (node.type === 'ExportAllDeclaration') {
      if (node.exportKind === 'type') {
        continue;
      }
      if (node.exported && node.exported.type === 'Identifier') {
        collected.add(node.exported.name);
        continue;
      }
      const target = resolveLocalModule(absPath, node.source.value);
      if (target) {
        collectExportsFromFile(target, collected, visited);
      }
      continue;
    }

    if (node.type === 'ExportNamedDeclaration') {
      if (node.exportKind === 'type') {
        continue;
      }

      if (node.declaration) {
        const decl = node.declaration;
        if (
          decl.type === 'TSTypeAliasDeclaration' ||
          decl.type === 'TSInterfaceDeclaration' ||
          decl.type === 'TSDeclareFunction'
        ) {
          continue;
        }
        if (decl.type === 'VariableDeclaration') {
          for (const declarator of decl.declarations) {
            collectPatternIdentifiers(declarator.id, collected);
          }
        } else if (decl.id && decl.id.type === 'Identifier') {
          collected.add(decl.id.name);
        }
      }

      if (Array.isArray(node.specifiers)) {
        for (const spec of node.specifiers) {
          if (spec.exportKind === 'type') {
            continue;
          }
          if (spec.exported.type === 'Identifier') {
            collected.add(spec.exported.name);
          } else if (spec.exported.type === 'Literal') {
            collected.add(String(spec.exported.value));
          }
        }
      }
    }
  }
}

/**
 * Carrega dinamicamente via AST os nomes de valor exportados pelo barrel
 * `components/ui/index.ts`, com cache por caminho absoluto e `mtimeMs`.
 *
 * @param {string} barrelPath
 * @returns {Set<string>}
 */
export function loadUiExports(barrelPath) {
  const absPath = path.resolve(barrelPath);
  if (!fs.existsSync(absPath)) {
    return new Set();
  }

  const { mtimeMs } = fs.statSync(absPath);
  const cached = cache.get(absPath);
  if (cached && cached.mtimeMs === mtimeMs) {
    return cached.exports;
  }

  const exports = new Set();
  collectExportsFromFile(absPath, exports, new Set());
  cache.set(absPath, { mtimeMs, exports });
  return exports;
}

/**
 * Limpa o cache em memória (útil em testes).
 */
export function clearUiExportsCache() {
  cache.clear();
}

import type { IdeaContext, IdeaFileInput, IdeaFileRejection } from '../../types/api';

/**
 * Pre-validation of the Markdown files attached to an `awaiting` idea (epic a3d8de89, D4/D5).
 *
 * Mirrors `backend/app/services/discover_context.py`, which is the authority: the backend revalidates everything
 * and answers per file. Parity is locked by `contracts/idea-context-file-cases.json` (codes and messages
 * included). A file is refused for the first reason that applies: format, empty, unreadable, duplicate, files
 * limit, characters limit; the files accepted before it in the same batch count for the limits.
 */
export const IDEA_FILES_MAX = 5;
export const IDEA_CONTEXT_CHARS_MAX = 200_000;
export const IDEA_FILE_NAME_MAX = 255;
export const FILE_EXTENSIONS = ['.md', '.markdown'];

export const CODE_FORMAT = 'file_format';
export const CODE_EMPTY = 'file_empty';
export const CODE_UNREADABLE = 'file_unreadable';
export const CODE_DUPLICATE = 'file_duplicate';
export const CODE_LIMIT = 'idea_context_limit';

const FORMAT_MESSAGE = 'Só arquivos Markdown (.md ou .markdown) com nome de até 255 caracteres, sem caracteres de controle, são aceitos';
const EMPTY_MESSAGE = 'O arquivo está vazio';
const UNREADABLE_MESSAGE = 'O arquivo não pôde ser lido como texto (UTF-8)';
const DUPLICATE_MESSAGE = 'Já existe um arquivo com esse nome no contexto, sem diferenciar maiúsculas de minúsculas';
const BOM = '﻿';
const BLANK = /^[ \t\n\r\f]*$/;

/** What the context already holds: the keys of the names, the files and the characters. */
export interface ContextUsage {
  nameKeys: Set<string>;
  files: number;
  chars: number;
}

export interface AcceptedFile {
  name: string;
  /** The content as the backend stores it: BOM removed. */
  content: string;
  charCount: number;
}

/** The name without regard to case: `toUpperCase().toLowerCase()` approximates the backend's `casefold` (ß, ſ). */
export function nameKey(name: string): string {
  return name.toUpperCase().toLowerCase();
}

/** `12345` as `12.345`, by hand: the same text as the backend's, whatever the browser's locale. */
export function formatCount(value: number): string {
  return String(value).replace(/\B(?=(\d{3})+(?!\d))/g, '.');
}

export function usageOf(context: IdeaContext): ContextUsage {
  return {
    nameKeys: new Set(context.files.map((file) => nameKey(file.name))),
    files: context.files.length,
    chars: context.limits.chars.used,
  };
}

/** Code points, not UTF-16 units: an emoji counts as one, as in the backend. */
export function countChars(text: string): number {
  return [...text].length;
}

/** Control characters other than tab, line feed, form feed and carriage return, or an isolated surrogate. */
function isUnreadable(text: string): boolean {
  for (let i = 0; i < text.length; i += 1) {
    const code = text.charCodeAt(i);
    if (code <= 0x08 || code === 0x0b || (code >= 0x0e && code <= 0x1f) || (code >= 0x7f && code <= 0x9f)) return true;
    if (code >= 0xd800 && code <= 0xdbff) {
      const next = text.charCodeAt(i + 1);
      if (!(next >= 0xdc00 && next <= 0xdfff)) return true;
      i += 1;
    } else if (code >= 0xdc00 && code <= 0xdfff) {
      return true;
    }
  }
  return false;
}

/** A name takes no control character at all (tab and line feed included) and no isolated surrogate. */
function hasBadNameChar(name: string): boolean {
  for (let i = 0; i < name.length; i += 1) {
    const code = name.charCodeAt(i);
    if (code <= 0x1f || (code >= 0x7f && code <= 0x9f)) return true;
  }
  return isUnreadable(name);
}

/** The name as a refusal echoes it: isolated surrogates become U+FFFD, as in the backend. */
function echoedName(name: string): string {
  return name.replace(/[\uD800-\uDBFF](?![\uDC00-\uDFFF])|(?<![\uD800-\uDBFF])[\uDC00-\uDFFF]/g, '\uFFFD');
}

function reject(name: string, code: string, message: string): IdeaFileRejection {
  return { name, code, message };
}

/**
 * The refusal for a name that is not Markdown, is too long or carries control characters or isolated surrogates,
 * or null: checked before reading the file.
 */
export function checkFileName(name: string): IdeaFileRejection | null {
  const lower = name.toLowerCase();
  if (
    !FILE_EXTENSIONS.some((extension) => lower.endsWith(extension)) ||
    countChars(name) > IDEA_FILE_NAME_MAX ||
    hasBadNameChar(name)
  ) {
    return reject(echoedName(name), CODE_FORMAT, FORMAT_MESSAGE);
  }
  return null;
}

/**
 * Bytes past which a file cannot fit even in an empty context: a code point takes at most 4 bytes in UTF-8, plus
 * the 3 of the BOM. A bigger file is refused by its size, before its bytes are read into the tab.
 */
export const IDEA_FILE_BYTES_MAX = 4 * IDEA_CONTEXT_CHARS_MAX + 3;

/** The refusal for a file too big to fit in any context, or null: checked by `File.size`, before reading it. */
export function checkFileSize(name: string, size: number): IdeaFileRejection | null {
  if (size <= IDEA_FILE_BYTES_MAX) return null;
  return reject(
    name,
    CODE_LIMIT,
    `O arquivo tem ${formatBytes(size)}, mais do que os ${formatCount(IDEA_CONTEXT_CHARS_MAX)} caracteres que cabem ` +
      'no contexto',
  );
}

/** The refusal for a file whose bytes are not UTF-8 text: the file is never sent. */
export function unreadableRejection(name: string): IdeaFileRejection {
  return reject(name, CODE_UNREADABLE, UNREADABLE_MESSAGE);
}

/** Decodes UTF-8 strictly (BOM removed), or null when the bytes are not valid UTF-8. */
export function decodeUtf8(buffer: ArrayBuffer): string | null {
  try {
    return new TextDecoder('utf-8', { fatal: true }).decode(buffer);
  } catch {
    return null;
  }
}

function checkFile(name: string, content: string, usage: ContextUsage): AcceptedFile | IdeaFileRejection {
  const refusedName = checkFileName(name);
  if (refusedName) return refusedName;
  const text = content.startsWith(BOM) ? content.slice(1) : content;
  if (BLANK.test(text)) return reject(name, CODE_EMPTY, EMPTY_MESSAGE);
  if (isUnreadable(text)) return reject(name, CODE_UNREADABLE, UNREADABLE_MESSAGE);
  if (usage.nameKeys.has(nameKey(name))) return reject(name, CODE_DUPLICATE, DUPLICATE_MESSAGE);
  if (usage.files >= IDEA_FILES_MAX) {
    return reject(name, CODE_LIMIT, `O contexto já tem ${IDEA_FILES_MAX} arquivos, o máximo: não cabe mais nenhum`);
  }
  const charCount = countChars(text);
  const left = Math.max(IDEA_CONTEXT_CHARS_MAX - usage.chars, 0);
  if (charCount > left) {
    return reject(
      name,
      CODE_LIMIT,
      `O arquivo tem ${formatCount(charCount)} caracteres e o contexto só comporta mais ${formatCount(left)} ` +
        `(máximo de ${formatCount(IDEA_CONTEXT_CHARS_MAX)})`,
    );
  }
  return { name, content: text, charCount };
}

/** Checks the files in order against `usage`; each accepted one counts for the next. `usage` is not changed. */
export function validateContextFiles(
  files: IdeaFileInput[],
  usage: ContextUsage,
): { accepted: AcceptedFile[]; rejected: IdeaFileRejection[] } {
  const running: ContextUsage = { nameKeys: new Set(usage.nameKeys), files: usage.files, chars: usage.chars };
  const accepted: AcceptedFile[] = [];
  const rejected: IdeaFileRejection[] = [];
  for (const { name, content } of files) {
    const result = checkFile(name, content, running);
    if ('code' in result) {
      rejected.push(result);
    } else {
      running.nameKeys.add(nameKey(name));
      running.files += 1;
      running.chars += result.charCount;
      accepted.push(result);
    }
  }
  return { accepted, rejected };
}

/** `1,2 KB` style size for the list of files (decimal units, comma as the decimal separator). */
export function formatBytes(bytes: number): string {
  if (bytes < 1000) return `${bytes} B`;
  const kb = bytes / 1000;
  if (kb < 1000) return `${kb.toFixed(kb < 10 ? 1 : 0).replace('.', ',')} KB`;
  return `${(kb / 1000).toFixed(1).replace('.', ',')} MB`;
}

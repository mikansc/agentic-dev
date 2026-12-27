import { decodeUtf8, checkFileName, formatBytes, formatCount, usageOf, validateContextFiles } from './ideaContextFiles';
import { makeIdeaContext, makeIdeaFile } from '../../test/factories';

describe('decodeUtf8', () => {
  it('decodes valid UTF-8 and drops the BOM', () => {
    const bytes = new TextEncoder().encode('﻿# Olá 😀');

    expect(decodeUtf8(bytes.buffer as ArrayBuffer)).toBe('# Olá 😀');
  });

  it('is null for bytes that are not UTF-8', () => {
    expect(decodeUtf8(new Uint8Array([0x23, 0xff, 0xfe, 0x41]).buffer)).toBeNull();
    expect(decodeUtf8(new Uint8Array([0xe9]).buffer)).toBeNull(); // "é" in Latin-1
  });
});

describe('checkFileName', () => {
  it('accepts .md and .markdown in any case and refuses the rest', () => {
    expect(checkFileName('A.MD')).toBeNull();
    expect(checkFileName('b.Markdown')).toBeNull();
    expect(checkFileName('c.pdf')?.code).toBe('file_format');
    expect(checkFileName('markdown')?.code).toBe('file_format');
  });
});

describe('usageOf', () => {
  it('reads the files, names and characters the context already holds', () => {
    const context = makeIdeaContext([
      makeIdeaFile({ name: 'Notas.MD', char_count: 40 }),
      makeIdeaFile({ id: 'f2', name: 'b.md', char_count: 2 }),
    ]);

    const usage = usageOf(context);

    expect([...usage.nameKeys].sort()).toEqual(['b.md', 'notas.md']);
    expect([usage.files, usage.chars]).toEqual([2, 42]);
  });
});

describe('validateContextFiles', () => {
  it('judges a file against the usage of the context it joins', () => {
    const usage = usageOf(makeIdeaContext([makeIdeaFile({ name: 'notas.md', char_count: 199_990 })]));

    const { accepted, rejected } = validateContextFiles(
      [
        { name: 'NOTAS.md', content: 'x' },
        { name: 'grande.md', content: 'x'.repeat(11) },
        { name: 'cabe.md', content: 'x'.repeat(10) },
      ],
      usage,
    );

    expect(accepted.map((file) => file.name)).toEqual(['cabe.md']);
    expect(rejected.map((file) => [file.name, file.code])).toEqual([
      ['NOTAS.md', 'file_duplicate'],
      ['grande.md', 'idea_context_limit'],
    ]);
    expect(rejected.map((file) => file.message)[1]).toBe(
      'O arquivo tem 11 caracteres e o contexto só comporta mais 10 (máximo de 200.000)',
    );
  });

  it('does not change the usage it is given', () => {
    const usage = usageOf(makeIdeaContext());

    validateContextFiles([{ name: 'a.md', content: 'texto' }], usage);

    expect([usage.nameKeys.size, usage.files, usage.chars]).toEqual([0, 0, 0]);
  });

  it('hands over the content without the BOM', () => {
    const { accepted } = validateContextFiles([{ name: 'a.md', content: '﻿# T' }], usageOf(makeIdeaContext()));

    expect(accepted).toEqual([{ name: 'a.md', content: '# T', charCount: 3 }]);
  });
});

describe('formatCount', () => {
  it.each([
    [0, '0'],
    [999, '999'],
    [1000, '1.000'],
    [200000, '200.000'],
    [1234567, '1.234.567'],
  ])('writes %i as %s', (value, text) => {
    expect(formatCount(value)).toBe(text);
  });
});

describe('formatBytes', () => {
  it.each([
    [0, '0 B'],
    [999, '999 B'],
    [1500, '1,5 KB'],
    [12345, '12 KB'],
    [2500000, '2,5 MB'],
  ])('writes %i bytes as %s', (bytes, text) => {
    expect(formatBytes(bytes)).toBe(text);
  });
});

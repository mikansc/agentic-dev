import { describe, expect, it } from 'vitest';
import { formatIssueIdea } from './formatIssueIdea';

const issue = {
  title: 'Exportar PDF',
  repository: 'acme/demo',
  number: 7,
  html_url: 'https://github.com/acme/demo/issues/7',
};

describe('formatIssueIdea', () => {
  it('puts the title, repo#number, link and body in that order', () => {
    expect(formatIssueIdea({ ...issue, body: 'Corpo da issue' })).toBe(
      'Exportar PDF\nacme/demo#7\nhttps://github.com/acme/demo/issues/7\n\nCorpo da issue',
    );
  });

  it.each([
    ['null', null],
    ['empty', ''],
    ['blank', ' \n\t '],
  ])('keeps only the title, repo#number and link when the body is %s', (_name, body) => {
    expect(formatIssueIdea({ ...issue, body })).toBe(
      'Exportar PDF\nacme/demo#7\nhttps://github.com/acme/demo/issues/7',
    );
  });

  it('keeps the whole body as it came, spaces and markup included', () => {
    const body = '  <b>primeira</b>\r\n\n' + 'x'.repeat(30_000) + '\n  ';
    expect(formatIssueIdea({ ...issue, body })).toBe(
      `Exportar PDF\nacme/demo#7\nhttps://github.com/acme/demo/issues/7\n\n${body}`,
    );
  });
});

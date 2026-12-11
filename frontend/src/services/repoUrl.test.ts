// @vitest-environment node
import { repoWebUrl } from './repoUrl';

describe('repoWebUrl', () => {
  it.each([
    ['https://github.com/acme/demo', 'https://github.com/acme/demo'],
    ['https://github.com/acme/demo.git', 'https://github.com/acme/demo'],
    ['https://github.com/acme/demo/', 'https://github.com/acme/demo'],
    ['git@github.com:acme/demo.git', 'https://github.com/acme/demo'],
    ['git@github.com:acme/demo', 'https://github.com/acme/demo'],
    ['https://example.com/other', 'https://example.com/other'],
  ])('%s → %s', (input, expected) => {
    expect(repoWebUrl(input)).toBe(expected);
  });
});

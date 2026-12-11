// @vitest-environment node
import { authorLabel } from './authorship';

describe('authorLabel', () => {
  it('shows users as they are', () => expect(authorLabel('octocat', false)).toBe('octocat'));
  it('marks names from before user accounts', () => expect(authorLabel('admin', true)).toBe('admin (legado)'));
  it('treats old snapshots without the flag as legacy', () => expect(authorLabel('local', undefined)).toBe('local (legado)'));
  it('shows a dash without a name', () => expect(authorLabel(null, undefined)).toBe('—'));
});

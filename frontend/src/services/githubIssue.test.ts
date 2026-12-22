// @vitest-environment node
import { describe, expect, it } from 'vitest';
import { githubIssueUrl, githubIssueUrlInput, parseGitHubIssueInput } from './githubIssue';

describe('parseGitHubIssueInput', () => {
  it.each([
    ['', { value: null, error: null }],
    ['   ', { value: null, error: null }],
    ['123', { value: 123, error: null }],
    ['  123  ', { value: 123, error: null }],
    ['#456', { value: 456, error: null }],
    ['  #456  ', { value: 456, error: null }],
    ['https://github.com/acme/demo/issues/789', { value: 789, error: null }],
    ['https://github.com/acme/demo/issues/789/', { value: 789, error: null }],
    ['https://github.com/acme/demo/issues/789?tab=1#issuecomment-2', { value: 789, error: null }],
  ])('accepts %j', (raw, expected) => {
    expect(parseGitHubIssueInput(raw)).toEqual(expected);
  });

  it.each([
    '0',
    '#0',
    '-1',
    '#-5',
    '12.5',
    'abc',
    'https://gitlab.com/acme/demo/issues/12',
    'https://github.com/acme/demo/pull/12',
    'https://github.com/acme/demo/issues/0',
    'http://github.com/acme/demo/issues/12',
  ])('rejects %j with a friendly error', (raw) => {
    const result = parseGitHubIssueInput(raw);
    expect(result.value).toBeNull();
    expect(result.error).toBeTruthy();
  });
});

describe('githubIssueUrlInput', () => {
  it('preserves trimmed GitHub issue URLs and returns null for plain numbers or invalid strings', () => {
    expect(githubIssueUrlInput('  https://github.com/acme/web/issues/42  ')).toBe(
      'https://github.com/acme/web/issues/42',
    );
    expect(githubIssueUrlInput('https://github.com/acme/web/issues/42?tab=1#top')).toBe(
      'https://github.com/acme/web/issues/42?tab=1#top',
    );
    expect(githubIssueUrlInput('42')).toBeNull();
    expect(githubIssueUrlInput('#42')).toBeNull();
    expect(githubIssueUrlInput('https://gitlab.com/acme/web/issues/42')).toBeNull();
    expect(githubIssueUrlInput('')).toBeNull();
  });
});

describe('githubIssueUrl', () => {
  it.each([
    ['https://github.com/acme/demo', 12, 'https://github.com/acme/demo/issues/12'],
    ['https://github.com/acme/demo.git', 12, 'https://github.com/acme/demo/issues/12'],
    ['https://github.com/acme/demo/', 12, 'https://github.com/acme/demo/issues/12'],
    ['git@github.com:acme/demo.git', 42, 'https://github.com/acme/demo/issues/42'],
    ['git@github.com:acme/demo', 42, 'https://github.com/acme/demo/issues/42'],
  ])('builds URL for %s #%i', (repoUrl, issueNumber, expected) => {
    expect(githubIssueUrl(repoUrl, issueNumber)).toBe(expected);
  });

  it.each([
    ['https://gitlab.com/acme/demo', 12],
    ['https://example.com/other', 12],
    ['https://github.com/acme', 12],
    ['https://github.com/acme/demo/extra', 12],
    ['', 12],
    ['https://github.com/acme/demo', 0],
    ['https://github.com/acme/demo', -3],
    ['https://github.com/acme/demo', 1.5],
  ])('returns null for %s #%s', (repoUrl, issueNumber) => {
    expect(githubIssueUrl(repoUrl, issueNumber)).toBeNull();
  });
});

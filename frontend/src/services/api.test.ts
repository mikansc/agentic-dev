import type { InternalAxiosRequestConfig } from 'axios';
import { afterEach, describe, expect, it } from 'vitest';
import { api, http } from './api';

const adapter = http.defaults.adapter;

afterEach(() => {
  http.defaults.adapter = adapter;
});

describe('listGitHubIssues', () => {
  it('sends the labels as repeated params, the way the API reads a list', async () => {
    let requested = '';
    http.defaults.adapter = async (config: InternalAxiosRequestConfig) => {
      requested = http.getUri(config);
      return { data: { items: [], next_page: null, truncated: false }, status: 200, statusText: 'OK', headers: {}, config };
    };
    await api.listGitHubIssues('p1', 2, { q: 'pdf', labels: ['bug', 'good first issue'], order: 'asc' });
    const url = new URL(requested, 'http://localhost');
    expect(url.pathname).toMatch(/\/projects\/p1\/github\/issues$/);
    expect(url.searchParams.getAll('labels')).toEqual(['bug', 'good first issue']);
    expect(Object.fromEntries(url.searchParams)).toMatchObject({ page: '2', q: 'pdf', order: 'asc' });
  });
});

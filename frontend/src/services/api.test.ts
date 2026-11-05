import type { InternalAxiosRequestConfig } from 'axios';
import { afterEach, describe, expect, it } from 'vitest';
import { api, http } from './api';

const adapter = http.defaults.adapter;

afterEach(() => {
  http.defaults.adapter = adapter;
});

describe('deleteModel', () => {
  function captureRequest() {
    const requests: { url: URL; body: unknown }[] = [];
    http.defaults.adapter = async (config: InternalAxiosRequestConfig) => {
      requests.push({ url: new URL(http.getUri(config), 'http://localhost'), body: config.data });
      return { data: null, status: 204, statusText: 'No Content', headers: {}, config };
    };
    return requests;
  }

  it('sends the title in the query, where the API reads it', async () => {
    const requests = captureRequest();
    await api.deleteModel('m1', 'Sonnet 5 & cia');
    expect(requests[0]?.url.pathname).toMatch(/\/models\/m1$/);
    expect(requests[0]?.url.searchParams.get('confirm_title')).toBe('Sonnet 5 & cia');
    expect(requests[0]?.body).toBeUndefined();
  });

  it('leaves the parameter out of a plain confirmation, so a model in use answers 409', async () => {
    const requests = captureRequest();
    await api.deleteModel('m1');
    expect(requests[0]?.url.searchParams.has('confirm_title')).toBe(false);
  });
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

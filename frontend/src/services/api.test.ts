import type { InternalAxiosRequestConfig } from 'axios';
import { afterEach, describe, expect, it } from 'vitest';
import { makeAgentCallDetail, makeAgentCallGroup, makeAgentCallPage } from '../test/usage';
import { makeCard, makeRun } from '../test/factories';
import type { AgentRun } from '../types/api';
import { AxiosError, AxiosHeaders } from 'axios';
import { agentNoticeMessages } from '../components/agents/AgentNotices';
import { api, http, manifestErrorMessage } from './api';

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
    await api.listGitHubIssues('p1', 2, { q: 'pdf', labels: ['bug', 'good first issue'], order: 'asc' }, 'repo-1');
    const url = new URL(requested, 'http://localhost');
    expect(url.pathname).toMatch(/\/projects\/p1\/github\/issues$/);
    expect(url.searchParams.getAll('labels')).toEqual(['bug', 'good first issue']);
    expect(Object.fromEntries(url.searchParams)).toMatchObject({
      page: '2',
      repository_id: 'repo-1',
      q: 'pdf',
      order: 'asc',
    });
  });
});

describe('agent calls (registro de chamadas, D7)', () => {
  function capture(body: unknown) {
    const urls: URL[] = [];
    http.defaults.adapter = async (config: InternalAxiosRequestConfig) => {
      urls.push(new URL(http.getUri(config), 'http://localhost'));
      return { data: body, status: 200, statusText: 'OK', headers: {}, config };
    };
    return urls;
  }

  it('lists the calls of a project with repeated list params, the way the API reads them', async () => {
    const urls = capture(makeAgentCallPage());
    const page = await api.getAgentCalls('p1', {
      from: '2026-10-01',
      to: '2026-10-30',
      tz: 'America/Sao_Paulo',
      status: ['failed', 'cancelled'],
      state: ['partial', 'none'],
      sort: 'cost',
      order: 'desc',
      limit: 50,
      offset: 0,
    });
    expect(urls[0]?.pathname).toMatch(/\/projects\/p1\/agent-calls$/);
    expect(urls[0]?.searchParams.getAll('status')).toEqual(['failed', 'cancelled']);
    expect(urls[0]?.searchParams.getAll('state')).toEqual(['partial', 'none']);
    expect(urls[0]?.searchParams.get('sort')).toBe('cost');
    expect(page.items[0]).toMatchObject({ steps_reported: true, tokens: { total: 4000 } });
  });

  it('reads one call with its steps from the project route', async () => {
    const urls = capture(makeAgentCallDetail());
    const call = await api.getAgentCall('p1', 'c1');
    expect(urls[0]?.pathname).toMatch(/\/projects\/p1\/agent-calls\/c1$/);
    expect(call.steps.map((s) => s.position)).toEqual([0, 1]);
    expect(call.steps[0]?.tools[0]).toEqual({ name: 'Bash', target: 'git commit' });
  });

  it('lists the call groups with signals and the current triage, from the project route', async () => {
    const urls = capture({
      items: [
        makeAgentCallGroup({
          triage: {
            decision: 'script',
            note: 'virar script',
            decided_by: { id: 'u1', email: 'ana@x.dev', github_login: 'ana' },
            decided_at: '2026-10-21T10:00:00Z',
            agent_version: 3,
          },
          agent_changed: true,
        }),
      ],
    });
    const groups = await api.getAgentCallGroups('p1', { from: '2026-10-01', to: '2026-10-30', tz: 'UTC' });
    expect(urls[0]?.pathname).toMatch(/\/projects\/p1\/agent-call-groups$/);
    expect(urls[0]?.searchParams.get('tz')).toBe('UTC');
    expect(groups.items[0]).toMatchObject({
      calls: 12,
      calls_without_cost: 3,
      signals: [{ key: 'mechanical_steps', active: true, lever: expect.any(String) }, { active: false }],
      triage: { decision: 'script', agent_version: 3 },
      agent_changed: true,
    });
  });

  it('saves the triage of a group with a PUT on the triage route and reads the decision back', async () => {
    const requests: { method?: string; url: URL; body: unknown }[] = [];
    http.defaults.adapter = async (config: InternalAxiosRequestConfig) => {
      requests.push({ method: config.method, url: new URL(http.getUri(config), 'http://localhost'), body: config.data });
      const body = { decision: 'keep', note: null, decided_by: null, decided_at: '2026-10-21T10:00:00Z', agent_version: 3 };
      return { data: body, status: 200, statusText: 'OK', headers: {}, config };
    };
    const write = { stage_kind: 'column', stage_key: 'doing', agent_id: 'a1', agent_name: 'Implementer', decision: 'keep' as const, note: null };
    const triage = await api.saveAgentCallTriage('p1', write);
    expect(requests[0]?.method).toBe('put');
    expect(requests[0]?.url.pathname).toMatch(/\/projects\/p1\/agent-call-groups\/triage$/);
    expect(JSON.parse(String(requests[0]?.body))).toEqual(write);
    expect(triage).toMatchObject({ decision: 'keep', agent_version: 3 });
  });

  it('keeps the run field that links a run to its call optional', () => {
    const run: AgentRun = makeRun({ usage_record_id: 'c1' });
    expect(run.usage_record_id).toBe('c1');
    expect(makeRun().usage_record_id).toBeUndefined();
  });
});

describe('listArchivedCards', () => {
  it('requests the finalized cards of the project with limit and offset', async () => {
    let requested = '';
    const page = { items: [makeCard({ is_archived: true, archived_at: '2026-12-01T10:00:00Z' })], total: 31, next_offset: 30 };
    http.defaults.adapter = async (config: InternalAxiosRequestConfig) => {
      requested = http.getUri(config);
      return { data: page, status: 200, statusText: 'OK', headers: {}, config };
    };
    const response = await api.listArchivedCards('p1', { limit: 30, offset: 30 });
    const url = new URL(requested, 'http://localhost');
    expect(url.pathname).toMatch(/\/projects\/p1\/cards\/archived$/);
    expect(Object.fromEntries(url.searchParams)).toEqual({ limit: '30', offset: '30' });
    expect(response).toEqual(page);
  });

  it('forwards the search, local period, epic and requester filters as query params', async () => {
    let requested = '';
    const page = { items: [], total: 0, next_offset: null };
    http.defaults.adapter = async (config: InternalAxiosRequestConfig) => {
      requested = http.getUri(config);
      return { data: page, status: 200, statusText: 'OK', headers: {}, config };
    };
    await api.listArchivedCards('p1', {
      q: 'login',
      from: '2026-12-01',
      to: '2026-12-15',
      tz: 'America/Sao_Paulo',
      epic_id: 'e1',
      requested_by_id: 'none',
      limit: 30,
      offset: 30,
    });
    const url = new URL(requested, 'http://localhost');
    expect(url.pathname).toMatch(/\/projects\/p1\/cards\/archived$/);
    expect(Object.fromEntries(url.searchParams)).toEqual({
      q: 'login',
      from: '2026-12-01',
      to: '2026-12-15',
      tz: 'America/Sao_Paulo',
      epic_id: 'e1',
      requested_by_id: 'none',
      limit: '30',
      offset: '30',
    });
  });
});

describe('getArchivedCardFilters', () => {
  it('requests the filter options of the project', async () => {
    let requested = '';
    const options = {
      epics: [{ id: 'e1', title: 'Autenticação', archived: false }],
      requesters: [{ id: 'u1', name: 'Ana' }],
      has_unrequested: true,
    };
    http.defaults.adapter = async (config: InternalAxiosRequestConfig) => {
      requested = http.getUri(config);
      return { data: options, status: 200, statusText: 'OK', headers: {}, config };
    };
    const response = await api.getArchivedCardFilters('p1');
    const url = new URL(requested, 'http://localhost');
    expect(url.pathname).toMatch(/\/projects\/p1\/cards\/archived\/filters$/);
    expect(response).toEqual(options);
  });
});

describe('moveCard', () => {
  function captureRequests() {
    const requests: { method?: string; url: URL; body: unknown }[] = [];
    http.defaults.adapter = async (config: InternalAxiosRequestConfig) => {
      requests.push({ method: config.method, url: new URL(http.getUri(config), 'http://localhost'), body: config.data });
      return { data: makeCard(), status: 200, statusText: 'OK', headers: {}, config };
    };
    return requests;
  }

  it('sends the target board as board_id, the field the API reads (D10)', async () => {
    const requests = captureRequests();
    await api.moveCard('c1', 'doing', { boardId: 'b2', force: true });
    expect(requests[0]?.method).toBe('post');
    expect(requests[0]?.url.pathname).toMatch(/\/cards\/c1\/move$/);
    expect(JSON.parse(String(requests[0]?.body))).toEqual({ column: 'doing', force: true, board_id: 'b2' });
  });

  it('keeps a same-board move without board_id', async () => {
    const requests = captureRequests();
    await api.moveCard('c1', 'review', { position: 2 });
    expect(JSON.parse(String(requests[0]?.body))).toEqual({ column: 'review', position: 2 });
  });
});

describe('provider profiles', () => {
  function captureRequests() {
    const requests: { method?: string; url: URL; body: unknown }[] = [];
    http.defaults.adapter = async (config: InternalAxiosRequestConfig) => {
      requests.push({ method: config.method, url: new URL(http.getUri(config), 'http://localhost'), body: config.data });
      return { data: null, status: 204, statusText: 'No Content', headers: {}, config };
    };
    return requests;
  }

  it('sends an edit without a token as it is, so the stored token stays', async () => {
    const requests = captureRequests();
    await api.updateProviderProfile('pp1', { name: 'GLM 2' });
    expect(requests[0]?.method).toBe('patch');
    expect(requests[0]?.url.pathname).toMatch(/\/provider-profiles\/pp1$/);
    expect(JSON.parse(requests[0]?.body as string)).toEqual({ name: 'GLM 2' });
  });

  it('deletes by id', async () => {
    const requests = captureRequests();
    await api.deleteProviderProfile('pp1');
    expect(requests[0]?.method).toBe('delete');
    expect(requests[0]?.url.pathname).toMatch(/\/provider-profiles\/pp1$/);
  });
});

describe('updateIdeaText', () => {
  it('patches the idea with the text and the revision the editor read, the fields the API reads', async () => {
    const requests: { method?: string; url: URL; body: unknown }[] = [];
    http.defaults.adapter = async (config: InternalAxiosRequestConfig) => {
      requests.push({ method: config.method, url: new URL(http.getUri(config), 'http://localhost'), body: config.data });
      return { data: null, status: 200, statusText: 'OK', headers: {}, config };
    };
    await api.updateIdeaText('i1', 'Novo texto', 3);
    expect(requests[0]?.method).toBe('patch');
    expect(requests[0]?.url.pathname).toMatch(/\/ideas\/i1$/);
    expect(JSON.parse(requests[0]?.body as string)).toEqual({ text: 'Novo texto', expected_revision: 3 });
  });
});

describe('updateIdeaTitle', () => {
  it('puts the new title with the title the editor read, the fields the API reads', async () => {
    const requests: { method?: string; url: URL; body: unknown }[] = [];
    http.defaults.adapter = async (config: InternalAxiosRequestConfig) => {
      requests.push({ method: config.method, url: new URL(http.getUri(config), 'http://localhost'), body: config.data });
      return { data: null, status: 200, statusText: 'OK', headers: {}, config };
    };
    await api.updateIdeaTitle('i1', 'Novo título', 'Título antigo');
    expect(requests[0]?.method).toBe('put');
    expect(requests[0]?.url.pathname).toMatch(/\/ideas\/i1\/title$/);
    expect(JSON.parse(requests[0]?.body as string)).toEqual({ title: 'Novo título', expected_title: 'Título antigo' });
  });
});

describe('startIdeaRefinement', () => {
  it('posts the revision the confirmation summarized to the start route', async () => {
    const requests: { method?: string; url: URL; body: unknown }[] = [];
    http.defaults.adapter = async (config: InternalAxiosRequestConfig) => {
      requests.push({ method: config.method, url: new URL(http.getUri(config), 'http://localhost'), body: config.data });
      return { data: null, status: 202, statusText: 'Accepted', headers: {}, config };
    };
    await api.startIdeaRefinement('i1', 4);
    expect(requests[0]?.method).toBe('post');
    expect(requests[0]?.url.pathname).toMatch(/\/ideas\/i1\/start$/);
    expect(JSON.parse(requests[0]?.body as string)).toEqual({ expected_revision: 4 });
  });
});

describe('getIdeaFile and deleteIdeaFile', () => {
  function recordRequests() {
    const requests: { method?: string; url: URL }[] = [];
    http.defaults.adapter = async (config: InternalAxiosRequestConfig) => {
      requests.push({ method: config.method, url: new URL(http.getUri(config), 'http://localhost') });
      return { data: null, status: 200, statusText: 'OK', headers: {}, config };
    };
    return requests;
  }

  it('reads the file of the idea with a GET on its own path', async () => {
    const requests = recordRequests();
    await api.getIdeaFile('i1', 'f9');
    expect(requests.map((r) => [r.method, r.url.pathname.replace(/^.*\/ideas/, '/ideas')])).toEqual([['get', '/ideas/i1/files/f9']]);
  });

  it('deletes the file of the idea with a DELETE on its own path', async () => {
    const requests = recordRequests();
    await api.deleteIdeaFile('i1', 'f9');
    expect(requests.map((r) => [r.method, r.url.pathname.replace(/^.*\/ideas/, '/ideas')])).toEqual([['delete', '/ideas/i1/files/f9']]);
  });
});

describe('addIdeaFiles', () => {
  it('posts every file in one request, the {files:[{name,content}]} body the API reads', async () => {
    const requests: { method?: string; url: URL; body: unknown }[] = [];
    http.defaults.adapter = async (config: InternalAxiosRequestConfig) => {
      requests.push({ method: config.method, url: new URL(http.getUri(config), 'http://localhost'), body: config.data });
      return { data: null, status: 200, statusText: 'OK', headers: {}, config };
    };
    await api.addIdeaFiles('i1', [
      { name: 'a.md', content: '# A' },
      { name: 'b.markdown', content: 'B' },
    ]);
    expect(requests).toHaveLength(1);
    expect(requests[0]?.method).toBe('post');
    expect(requests[0]?.url.pathname).toMatch(/\/ideas\/i1\/files$/);
    expect(JSON.parse(requests[0]?.body as string)).toEqual({
      files: [
        { name: 'a.md', content: '# A' },
        { name: 'b.markdown', content: 'B' },
      ],
    });
  });
});

describe('idea links', () => {
  function capture() {
    const requests: { method?: string; url: URL; body: unknown }[] = [];
    http.defaults.adapter = async (config: InternalAxiosRequestConfig) => {
      requests.push({ method: config.method, url: new URL(http.getUri(config), 'http://localhost'), body: config.data });
      return { data: null, status: 200, statusText: 'OK', headers: {}, config };
    };
    return requests;
  }

  it('posts the address, title and description to the links of the idea', async () => {
    const requests = capture();
    await api.addIdeaLink('i1', { url: 'https://exemplo.com', title: 'Docs', description: 'Guia' });
    expect(requests).toHaveLength(1);
    expect(requests[0]?.method).toBe('post');
    expect(requests[0]?.url.pathname).toMatch(/\/ideas\/i1\/links$/);
    expect(JSON.parse(requests[0]?.body as string)).toEqual({
      url: 'https://exemplo.com',
      title: 'Docs',
      description: 'Guia',
    });
  });

  it('deletes the link by its id under the idea', async () => {
    const requests = capture();
    await api.removeIdeaLink('i1', 'l9');
    expect(requests[0]?.method).toBe('delete');
    expect(requests[0]?.url.pathname).toMatch(/\/ideas\/i1\/links\/l9$/);
  });
});

function apiError(status: number, data: Record<string, unknown>): AxiosError {
  const config = { headers: new AxiosHeaders() };
  return new AxiosError('Request failed', 'ERR_BAD_REQUEST', config, null, {
    status,
    statusText: '',
    headers: {},
    config,
    data,
  });
}

describe('manifestErrorMessage (D12/D13)', () => {
  it('lists the offending steps of chain_invalid', () => {
    const error = apiError(422, {
      detail: 'Cadeia inválida',
      code: 'chain_invalid',
      errors: [{ loc: ['columns', 'doing', 1], msg: 'Passo 2 sem produtor.' }],
    });
    expect(manifestErrorMessage(error)).toBe('Passo 2 sem produtor.');
  });

  it('lists project, board and column of manifest_breaks_chain', () => {
    const error = apiError(409, {
      detail: 'O manifesto quebraria cadeias em uso.',
      code: 'manifest_breaks_chain',
      usages: [{ project_name: 'Outro', board_name: 'Kanban', target_name: 'Doing' }],
    });
    expect(manifestErrorMessage(error)).toBe(
      'O manifesto quebraria cadeias em uso. Cadeias afetadas: Outro › Kanban › Doing.',
    );
  });
});

describe('agentNoticeMessages with manifest warnings (D20)', () => {
  it('appends the warnings after the registration notices', () => {
    const messages = agentNoticeMessages({
      agentName: 'Dev',
      model: null,
      fallbackModel: null,
      command: 'run.sh',
      manifestWarnings: [{ code: 'command_without_prompt', message: 'Sem {prompt}.' }],
    });
    expect(messages).toHaveLength(2);
    expect(messages[1]).toBe('Sem {prompt}.');
  });
});

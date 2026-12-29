import {
  AGENT_EDIT_PARAM,
  agentEditPath,
  BACK_TO_DASHBOARD_LABEL,
  boardCardPath,
  boardPath,
  boardSettingsPath,
  discoverBackPath,
  discoverState,
  usageCallPath,
  epicBoardPath,
  epicPath,
  ideaPath,
  ideaReviewPath,
  GLOBAL_SETTINGS_PATH,
  isNotesPath,
  isRunnerPath,
  isSettingsPath,
  MODELS_PATH,
  NOTES_LABEL,
  NOTES_PATH,
  parseEpicsTab,
  parseEpicTab,
  parsePipelinesTab,
  parseProjectPath,
  projectPath,
  projectSettingsPath,
  RUNNER_LABEL,
  RUNNER_PATH,
  SECTION_LABELS,
  SETTINGS_LABEL,
  SETTINGS_PATH,
  switchProjectPath,
  TEMPLATES_CREATE_LABEL,
  TEMPLATES_LABEL,
  TEMPLATES_PATH,
  TOKENS_PATH,
  USERS_PATH,
} from './paths';

describe('projectPath', () => {
  it('builds section paths, omitting default tabs', () => {
    expect(projectPath('a')).toBe('/projects/a/board');
    expect(projectPath('a', 'epics', 'archive')).toBe('/projects/a/epics/archive');
    expect(projectPath('a', 'epics', 'active')).toBe('/projects/a/epics');
    expect(projectPath('a', 'finished')).toBe('/projects/a/finished');
    expect(projectPath('a', 'settings')).toBe('/projects/a/settings');
    expect(projectPath('a', 'settings', 'general')).toBe('/projects/a/settings');
    expect(projectPath('a', 'settings', 'usage')).toBe('/projects/a/settings/usage');
  });
});

describe('parseProjectPath', () => {
  it('reads project, section and tab', () => {
    expect(parseProjectPath('/projects/a/settings/boards/SPEC')).toEqual({ projectId: 'a', section: 'settings', tab: 'boards' });
    expect(parseProjectPath('/projects/a/board')).toEqual({ projectId: 'a', section: 'board', tab: null });
    expect(parseProjectPath('/projects/a/finished')).toEqual({ projectId: 'a', section: 'finished', tab: null });
    expect(parseProjectPath('/projects/a/settings')).toEqual({ projectId: 'a', section: 'settings', tab: null });
    expect(parseProjectPath('/projects/a/settings/usage')).toEqual({ projectId: 'a', section: 'settings', tab: 'usage' });
  });

  it('falls back to the board for unknown or missing sections', () => {
    expect(parseProjectPath('/projects/a')).toEqual({ projectId: 'a', section: 'board', tab: null });
    expect(parseProjectPath('/projects/a/xyz')).toEqual({ projectId: 'a', section: 'board', tab: null });
    // Pipelines moved into the properties (feature 026): the old address is no longer a section.
    expect(parseProjectPath('/projects/a/pipelines')).toEqual({ projectId: 'a', section: 'board', tab: null });
    // So did Agentes: the catalog is at /settings/agents.
    expect(parseProjectPath('/projects/a/agents')).toEqual({ projectId: 'a', section: 'board', tab: null });
    // The runner page moved to the app level (D12): the old project address is no longer a section.
    expect(parseProjectPath('/projects/a/runner')).toEqual({ projectId: 'a', section: 'board', tab: null });
  });

  it('returns null outside a project', () => {
    expect(parseProjectPath('/')).toBeNull();
    expect(parseProjectPath('/projects')).toBeNull();
    expect(parseProjectPath('/settings')).toBeNull();
  });
});

describe('switchProjectPath', () => {
  it.each([
    ['/projects/a/board', '/projects/b/board'],
    ['/projects/a/epics', '/projects/b/epics'],
    ['/projects/a/epics/archive', '/projects/b/epics/archive'],
    ['/projects/a/finished', '/projects/b/finished'],
    ['/projects/a/settings/pipelines/discover', '/projects/b/settings/pipelines'],
    ['/projects/a/settings/boards/SPEC', '/projects/b/settings/boards'],
    // The board of the Kanban is per project: switching drops `?board=` (FR-025).
    ['/projects/a/board?board=SPEC', '/projects/b/board'],
    ['/projects/a/runner', '/projects/b/board'],
    ['/projects/a/settings', '/projects/b/settings'],
    ['/projects/a/settings/usage', '/projects/b/settings/usage'],
    ['/projects/a/settings/agents', '/projects/b/settings/agents'],
    ['/projects/a/discover', '/projects/b/discover'],
    ['/projects/a/discover/i1', '/projects/b/discover'],
    ['/projects/a/discover/i1/review', '/projects/b/discover'],
    // `?agent=` is dropped with the query when the project changes, even on the agents page.
    ['/projects/a/settings/agents?agent=11111111-1111-4111-8111-111111111111', '/projects/b/settings/agents'],
    ['/projects/a/settings/agents?scope=global&agent=x#top', '/projects/b/settings/agents'],
    ['/', '/projects/b/board'],
  ])('%s → %s', (from, to) => {
    expect(switchProjectPath(from, 'b')).toBe(to);
  });
});

describe('agentEditPath', () => {
  const id = '11111111-1111-4111-8111-111111111111';

  it('abre a edição do agente em Propriedades › Agentes', () => {
    expect(AGENT_EDIT_PARAM).toBe('agent');
    expect(agentEditPath('p1', id)).toBe(`/projects/p1/settings/agents?agent=${id}`);
  });

  it('preserva os filtros ativos e substitui um agent anterior', () => {
    expect(agentEditPath('p1', id, '?scope=project&tag=t1')).toBe(`/projects/p1/settings/agents?scope=project&tag=t1&agent=${id}`);
    expect(agentEditPath('p1', id, `?agent=other&q=dev`)).toBe(`/projects/p1/settings/agents?agent=${id}&q=dev`);
  });
});

describe('tab parsing', () => {
  it('defaults unknown tabs', () => {
    expect(parseEpicsTab('archive')).toBe('archive');
    expect(parseEpicsTab('xyz')).toBe('active');
    expect(parseEpicsTab(undefined)).toBe('active');
    expect(parseEpicTab(undefined)).toBe('produto');
    expect(parseEpicTab('tecnico')).toBe('tecnico');
    expect(parseEpicTab('xyz')).toBeNull();
    expect(parsePipelinesTab('phases')).toBe('discover');
    expect(parsePipelinesTab('technical')).toBe('technical');
    expect(parsePipelinesTab('card_generation')).toBe('card_generation');
    expect(parsePipelinesTab('xyz')).toBe('discover');
  });
});

describe('properties and boards (feature 026)', () => {
  it('builds the properties pages', () => {
    expect(projectSettingsPath('a')).toBe('/projects/a/settings');
    expect(projectSettingsPath('a', 'usage')).toBe('/projects/a/settings/usage');
    expect(projectSettingsPath('a', 'agents')).toBe('/projects/a/settings/agents');
    expect(projectSettingsPath('a', 'pipelines')).toBe('/projects/a/settings/pipelines');
    expect(projectSettingsPath('a', 'pipelines', 'discover')).toBe('/projects/a/settings/pipelines');
    expect(projectSettingsPath('a', 'pipelines', 'technical')).toBe('/projects/a/settings/pipelines/technical');
    expect(projectSettingsPath('a', 'boards')).toBe('/projects/a/settings/boards');
    expect(boardSettingsPath('a', 'SPEC')).toBe('/projects/a/settings/boards/SPEC');
  });

  it('puts the board of the Kanban in the query, except the default one', () => {
    expect(boardPath('a')).toBe('/projects/a/board');
    expect(boardPath('a', null)).toBe('/projects/a/board');
    expect(boardPath('a', 'SPEC')).toBe('/projects/a/board?board=SPEC');
  });

  it('adds the open card key to the board address (D5, D11)', () => {
    expect(boardCardPath('a', 'AD-1')).toBe('/projects/a/board?card=AD-1');
    expect(boardCardPath('a', 'AD-1', null)).toBe('/projects/a/board?card=AD-1');
    expect(boardCardPath('a', 'SPEC-1', 'SPEC')).toBe('/projects/a/board?board=SPEC&card=SPEC-1');
    expect(boardCardPath('a', 'DEV/1', 'DEV')).toBe('/projects/a/board?board=DEV&card=DEV%2F1');
  });
});

describe('settings area', () => {
  it('names the account settings area', () => {
    expect(SETTINGS_PATH).toBe('/settings');
    expect(SETTINGS_LABEL).toBe('Configurações');
    expect(BACK_TO_DASHBOARD_LABEL).toBe('Voltar ao dashboard');
  });

  it('holds the account pages', () => {
    expect(GLOBAL_SETTINGS_PATH).toBe('/settings/globals');
    expect(MODELS_PATH).toBe('/settings/models');
    expect(TOKENS_PATH).toBe('/settings/tokens');
    expect(USERS_PATH).toBe('/settings/users');
  });

  it.each(['/settings', '/settings/', '/settings/globals', '/settings/tokens', '/settings/users'])('%s is inside it', (path) => {
    expect(isSettingsPath(path)).toBe(true);
  });

  it.each(['/', '/projects/a/settings', '/settingsx', '/tokens', '/login'])('%s is outside it', (path) => {
    expect(isSettingsPath(path)).toBe(false);
  });
});

describe('finished section', () => {
  it('is labeled Finalizados between Épicos and Propriedades', () => {
    expect(SECTION_LABELS.finished).toBe('Finalizados');
    expect(Object.keys(SECTION_LABELS)).toEqual(['board', 'discover', 'epics', 'finished', 'settings']);
  });
});

describe('discover paths', () => {
  it('builds idea, review and epic addresses', () => {
    expect(projectPath('a', 'discover')).toBe('/projects/a/discover');
    expect(ideaPath('a', 'i1')).toBe('/projects/a/discover/i1');
    expect(ideaReviewPath('a', 'i1')).toBe('/projects/a/discover/i1/review');
    expect(epicPath('a', 'e1')).toBe('/projects/a/epics/e1');
    expect(epicPath('a', 'e1', 'tarefas')).toBe('/projects/a/epics/e1/tarefas');
    expect(epicBoardPath('a', 'e1')).toBe('/projects/a/board?epic=e1');
    expect(epicBoardPath('a', 'e1', 'SPEC')).toBe('/projects/a/board?board=SPEC&epic=e1');
    expect(parseProjectPath('/projects/a/discover/i1')).toEqual({ projectId: 'a', section: 'discover', tab: 'i1' });
  });
});

describe('usageCallPath', () => {
  it('opens one agent call under Properties > Consumo', () => {
    expect(usageCallPath('a', 'c1')).toBe('/projects/a/settings/usage/calls/c1');
  });
});

describe('runner page', () => {
  it('lives at the app level, outside any project', () => {
    expect(RUNNER_PATH).toBe('/runner');
    expect(RUNNER_LABEL).toBe('Runner');
    expect(parseProjectPath(RUNNER_PATH)).toBeNull();
    expect(Object.keys(SECTION_LABELS)).not.toContain('runner');
  });

  it('recognizes its address', () => {
    expect(isRunnerPath('/runner')).toBe(true);
    expect(isRunnerPath('/runner/x')).toBe(true);
    expect(isRunnerPath('/runners')).toBe(false);
    expect(isRunnerPath('/projects/a/runner')).toBe(false);
  });
});

describe('templates page', () => {
  it('lives at the app level and names its create action once', () => {
    expect(TEMPLATES_PATH).toBe('/templates');
    expect(TEMPLATES_LABEL).toBe('Templates');
    expect(TEMPLATES_CREATE_LABEL).toBe('Criar a partir de um template');
  });
});

describe('notes page', () => {
  it('lives at the app level, outside any project', () => {
    expect(NOTES_PATH).toBe('/notes');
    expect(NOTES_LABEL).toBe('Notas');
    expect(parseProjectPath(NOTES_PATH)).toBeNull();
    expect(Object.keys(SECTION_LABELS)).not.toContain('notes');
  });

  it('recognizes its address', () => {
    expect(isNotesPath('/notes')).toBe(true);
    expect(isNotesPath('/notes/x')).toBe(true);
    expect(isNotesPath('/notesx')).toBe(false);
    expect(isNotesPath('/projects/a/notes')).toBe(false);
  });
});

describe('discoverBackPath', () => {
  it('returns to the filtered Discover when the state carries a query string', () => {
    expect(discoverBackPath('a', { discoverSearch: '?status=closed&q=api' })).toBe('/projects/a/discover?status=closed&q=api');
  });

  it.each([undefined, null, 'x', 3, {}, { discoverSearch: 5 }, { discoverSearch: 'status=closed' }, { discoverSearch: '?' }])(
    'returns to all the ideas for the invalid state %j',
    (state) => {
      expect(discoverBackPath('a', state)).toBe('/projects/a/discover');
    },
  );

  it('discoverState keeps only a non-empty search', () => {
    expect(discoverState('?q=x')).toEqual({ discoverSearch: '?q=x' });
    expect(discoverState('')).toBeUndefined();
    expect(discoverState('?')).toBeUndefined();
  });
});

import {
  BACK_TO_DASHBOARD_LABEL,
  boardPath,
  boardSettingsPath,
  deliveryPath,
  ideaPath,
  ideaReviewPath,
  GLOBAL_SETTINGS_PATH,
  isSettingsPath,
  parseDeliveriesTab,
  parsePipelinesTab,
  parseProjectPath,
  projectPath,
  projectSettingsPath,
  SETTINGS_LABEL,
  SETTINGS_PATH,
  switchProjectPath,
  TOKENS_PATH,
  USERS_PATH,
} from './paths';

describe('projectPath', () => {
  it('builds section paths, omitting default tabs', () => {
    expect(projectPath('a')).toBe('/projects/a/board');
    expect(projectPath('a', 'deliveries', 'archive')).toBe('/projects/a/deliveries/archive');
    expect(projectPath('a', 'deliveries', 'active')).toBe('/projects/a/deliveries');
    expect(projectPath('a', 'settings')).toBe('/projects/a/settings');
    expect(projectPath('a', 'settings', 'general')).toBe('/projects/a/settings');
    expect(projectPath('a', 'settings', 'usage')).toBe('/projects/a/settings/usage');
  });
});

describe('parseProjectPath', () => {
  it('reads project, section and tab', () => {
    expect(parseProjectPath('/projects/a/settings/boards/SPEC')).toEqual({ projectId: 'a', section: 'settings', tab: 'boards' });
    expect(parseProjectPath('/projects/a/board')).toEqual({ projectId: 'a', section: 'board', tab: null });
    expect(parseProjectPath('/projects/a/settings')).toEqual({ projectId: 'a', section: 'settings', tab: null });
    expect(parseProjectPath('/projects/a/settings/usage')).toEqual({ projectId: 'a', section: 'settings', tab: 'usage' });
  });

  it('falls back to the board for unknown or missing sections', () => {
    expect(parseProjectPath('/projects/a')).toEqual({ projectId: 'a', section: 'board', tab: null });
    expect(parseProjectPath('/projects/a/xyz')).toEqual({ projectId: 'a', section: 'board', tab: null });
    // Pipelines moved into the properties (feature 026): the old address is no longer a section.
    expect(parseProjectPath('/projects/a/pipelines')).toEqual({ projectId: 'a', section: 'board', tab: null });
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
    ['/projects/a/deliveries', '/projects/b/deliveries'],
    ['/projects/a/deliveries/archive', '/projects/b/deliveries/archive'],
    ['/projects/a/settings/pipelines/discover', '/projects/b/settings/pipelines'],
    ['/projects/a/settings/boards/SPEC', '/projects/b/settings/boards'],
    // The board of the Kanban is per project: switching drops `?board=` (FR-025).
    ['/projects/a/board?board=SPEC', '/projects/b/board'],
    ['/projects/a/agents', '/projects/b/agents'],
    ['/projects/a/runner', '/projects/b/runner'],
    ['/projects/a/settings', '/projects/b/settings'],
    ['/projects/a/settings/usage', '/projects/b/settings/usage'],
    ['/projects/a/discover', '/projects/b/discover'],
    ['/projects/a/discover/i1', '/projects/b/discover'],
    ['/projects/a/discover/i1/review', '/projects/b/discover'],
    ['/', '/projects/b/board'],
  ])('%s → %s', (from, to) => {
    expect(switchProjectPath(from, 'b')).toBe(to);
  });
});

describe('tab parsing', () => {
  it('defaults unknown tabs', () => {
    expect(parseDeliveriesTab('archive')).toBe('archive');
    expect(parseDeliveriesTab('xyz')).toBe('active');
    expect(parseDeliveriesTab(undefined)).toBe('active');
    expect(parsePipelinesTab('columns')).toBe('phases');
    expect(parsePipelinesTab('discover')).toBe('discover');
    expect(parsePipelinesTab('xyz')).toBe('phases');
  });
});

describe('properties and boards (feature 026)', () => {
  it('builds the properties pages', () => {
    expect(projectSettingsPath('a')).toBe('/projects/a/settings');
    expect(projectSettingsPath('a', 'usage')).toBe('/projects/a/settings/usage');
    expect(projectSettingsPath('a', 'pipelines')).toBe('/projects/a/settings/pipelines');
    expect(projectSettingsPath('a', 'pipelines', 'phases')).toBe('/projects/a/settings/pipelines');
    expect(projectSettingsPath('a', 'pipelines', 'discover')).toBe('/projects/a/settings/pipelines/discover');
    expect(projectSettingsPath('a', 'boards')).toBe('/projects/a/settings/boards');
    expect(boardSettingsPath('a', 'SPEC')).toBe('/projects/a/settings/boards/SPEC');
  });

  it('puts the board of the Kanban in the query, except the default one', () => {
    expect(boardPath('a')).toBe('/projects/a/board');
    expect(boardPath('a', null)).toBe('/projects/a/board');
    expect(boardPath('a', 'SPEC')).toBe('/projects/a/board?board=SPEC');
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

describe('discover paths', () => {
  it('builds idea, review and delivery addresses', () => {
    expect(projectPath('a', 'discover')).toBe('/projects/a/discover');
    expect(ideaPath('a', 'i1')).toBe('/projects/a/discover/i1');
    expect(ideaReviewPath('a', 'i1')).toBe('/projects/a/discover/i1/review');
    expect(deliveryPath('a', 'd1')).toBe('/projects/a/deliveries?delivery=d1');
    expect(parseProjectPath('/projects/a/discover/i1')).toEqual({ projectId: 'a', section: 'discover', tab: 'i1' });
  });
});

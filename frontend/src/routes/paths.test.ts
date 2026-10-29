import {
  BACK_TO_DASHBOARD_LABEL,
  deliveryPath,
  ideaPath,
  ideaReviewPath,
  GLOBAL_SETTINGS_PATH,
  isSettingsPath,
  parseDeliveriesTab,
  parsePipelinesTab,
  parseSettingsTab,
  parseProjectPath,
  projectPath,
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
    expect(projectPath('a', 'pipelines', 'phases')).toBe('/projects/a/pipelines');
    expect(projectPath('a', 'pipelines', 'columns')).toBe('/projects/a/pipelines/columns');
    expect(projectPath('a', 'settings')).toBe('/projects/a/settings');
    expect(projectPath('a', 'settings', 'general')).toBe('/projects/a/settings');
    expect(projectPath('a', 'settings', 'usage')).toBe('/projects/a/settings/usage');
  });
});

describe('parseProjectPath', () => {
  it('reads project, section and tab', () => {
    expect(parseProjectPath('/projects/a/pipelines/columns')).toEqual({ projectId: 'a', section: 'pipelines', tab: 'columns' });
    expect(parseProjectPath('/projects/a/board')).toEqual({ projectId: 'a', section: 'board', tab: null });
    expect(parseProjectPath('/projects/a/settings')).toEqual({ projectId: 'a', section: 'settings', tab: null });
    expect(parseProjectPath('/projects/a/settings/usage')).toEqual({ projectId: 'a', section: 'settings', tab: 'usage' });
  });

  it('falls back to the board for unknown or missing sections', () => {
    expect(parseProjectPath('/projects/a')).toEqual({ projectId: 'a', section: 'board', tab: null });
    expect(parseProjectPath('/projects/a/xyz')).toEqual({ projectId: 'a', section: 'board', tab: null });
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
    ['/projects/a/pipelines', '/projects/b/pipelines'],
    ['/projects/a/pipelines/columns', '/projects/b/pipelines/columns'],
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
    expect(parsePipelinesTab('columns')).toBe('columns');
    expect(parsePipelinesTab('discover')).toBe('discover');
    expect(parsePipelinesTab('xyz')).toBe('phases');
    expect(parseSettingsTab('usage')).toBe('usage');
    expect(parseSettingsTab('general')).toBe('general');
    expect(parseSettingsTab('xyz')).toBe('general');
    expect(parseSettingsTab(undefined)).toBe('general');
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

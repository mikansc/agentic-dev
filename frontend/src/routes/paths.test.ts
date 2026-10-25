import { parseDeliveriesTab, parsePipelinesTab, parseProjectPath, projectPath, switchProjectPath } from './paths';

describe('projectPath', () => {
  it('builds section paths, omitting default tabs', () => {
    expect(projectPath('a')).toBe('/projects/a/board');
    expect(projectPath('a', 'deliveries', 'archive')).toBe('/projects/a/deliveries/archive');
    expect(projectPath('a', 'deliveries', 'active')).toBe('/projects/a/deliveries');
    expect(projectPath('a', 'pipelines', 'phases')).toBe('/projects/a/pipelines');
    expect(projectPath('a', 'pipelines', 'columns')).toBe('/projects/a/pipelines/columns');
    expect(projectPath('a', 'settings')).toBe('/projects/a/settings');
  });
});

describe('parseProjectPath', () => {
  it('reads project, section and tab', () => {
    expect(parseProjectPath('/projects/a/pipelines/columns')).toEqual({ projectId: 'a', section: 'pipelines', tab: 'columns' });
    expect(parseProjectPath('/projects/a/board')).toEqual({ projectId: 'a', section: 'board', tab: null });
    expect(parseProjectPath('/projects/a/settings')).toEqual({ projectId: 'a', section: 'settings', tab: null });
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
    expect(parsePipelinesTab('xyz')).toBe('phases');
  });
});

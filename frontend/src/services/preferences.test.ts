import {
  lastBoardKey,
  panelSettingsKey,
  readAgentCatalogView,
  readLastBoardId,
  readNotesView,
  readPanelSettings,
  readRecent,
  readSidebarCollapsed,
  removeRecent,
  touchRecent,
  writeAgentCatalogView,
  writeLastBoardId,
  writeNotesView,
  writePanelSetting,
  writeSidebarCollapsed,
} from './preferences';

describe('preferences', () => {
  beforeEach(() => localStorage.clear());
  afterEach(() => vi.restoreAllMocks());

  it('keeps the most recent project first, without duplicates, up to 5', () => {
    for (const id of ['p1', 'p2', 'p3', 'p4', 'p5', 'p6']) touchRecent('alice', id);
    touchRecent('alice', 'p3');
    expect(readRecent('alice')).toEqual(['p3', 'p6', 'p5', 'p4', 'p2']);
  });

  it('removes a project', () => {
    touchRecent('alice', 'p1');
    touchRecent('alice', 'p2');
    removeRecent('alice', 'p1');
    expect(readRecent('alice')).toEqual(['p2']);
  });

  it('keeps users apart', () => {
    touchRecent('alice', 'p1');
    touchRecent('bob', 'p2');
    expect(readRecent('alice')).toEqual(['p1']);
    expect(readRecent('bob')).toEqual(['p2']);
  });

  it('ignores invalid stored values', () => {
    localStorage.setItem('agentic:v1:alice:recent-projects', '{not json');
    expect(readRecent('alice')).toEqual([]);
    localStorage.setItem('agentic:v1:alice:recent-projects', JSON.stringify([1, 2]));
    expect(readRecent('alice')).toEqual([]);
  });

  it('works when storage is unavailable', () => {
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new Error('blocked');
    });
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('blocked');
    });
    expect(readRecent('alice')).toEqual([]);
    expect(() => touchRecent('alice', 'p1')).not.toThrow();
    expect(readSidebarCollapsed('alice')).toBeNull();
    expect(() => writeSidebarCollapsed('alice', true)).not.toThrow();
    expect(readAgentCatalogView('alice')).toBeNull();
    expect(() => writeAgentCatalogView('alice', 'grid')).not.toThrow();
    expect(readNotesView('alice')).toBeNull();
    expect(() => writeNotesView('alice', 'grid')).not.toThrow();
  });

  it('stores the sidebar state', () => {
    expect(readSidebarCollapsed('alice')).toBeNull();
    writeSidebarCollapsed('alice', true);
    expect(readSidebarCollapsed('alice')).toBe(true);
    writeSidebarCollapsed('alice', false);
    expect(readSidebarCollapsed('alice')).toBe(false);
  });

  it('stores the agent catalog view under one panel-settings key', () => {
    expect(readAgentCatalogView('alice')).toBeNull();
    writeAgentCatalogView('alice', 'grid');
    expect(readAgentCatalogView('alice')).toBe('grid');
    expect(panelSettingsKey('alice')).toBe('agentic:v1:alice:panel-settings');
    expect(JSON.parse(localStorage.getItem(panelSettingsKey('alice'))!)).toEqual({ agentCatalogView: 'grid' });
  });

  it('updates one panel setting without dropping the others', () => {
    writeAgentCatalogView('alice', 'grid');
    writePanelSetting('alice', 'sidebarDensity', 'compact');
    expect(readPanelSettings('alice')).toEqual({ agentCatalogView: 'grid', sidebarDensity: 'compact' });

    writeAgentCatalogView('alice', 'list');
    expect(readPanelSettings('alice')).toEqual({ agentCatalogView: 'list', sidebarDensity: 'compact' });
  });

  it('keeps panel settings apart per user', () => {
    writeAgentCatalogView('alice', 'grid');
    expect(readAgentCatalogView('bob')).toBeNull();
    expect(readPanelSettings('bob')).toEqual({});
  });

  it('ignores invalid panel settings', () => {
    localStorage.setItem(panelSettingsKey('alice'), '{not json');
    expect(readPanelSettings('alice')).toEqual({});
    expect(readAgentCatalogView('alice')).toBeNull();

    localStorage.setItem(panelSettingsKey('alice'), JSON.stringify(['grid']));
    expect(readPanelSettings('alice')).toEqual({});

    localStorage.setItem(panelSettingsKey('alice'), JSON.stringify({ agentCatalogView: 'table' }));
    expect(readPanelSettings('alice')).toEqual({ agentCatalogView: 'table' });
    expect(readAgentCatalogView('alice')).toBeNull();
  });

  it('stores the notes view under panel-settings without dropping other settings', () => {
    expect(readNotesView('alice')).toBeNull();
    writeAgentCatalogView('alice', 'grid');
    writeNotesView('alice', 'grid');
    expect(readNotesView('alice')).toBe('grid');
    expect(readNotesView('bob')).toBeNull();
    expect(JSON.parse(localStorage.getItem(panelSettingsKey('alice'))!)).toEqual({
      agentCatalogView: 'grid',
      notesView: 'grid',
    });

    writeNotesView('alice', 'list');
    expect(readNotesView('alice')).toBe('list');
    expect(readAgentCatalogView('alice')).toBe('grid');

    localStorage.setItem(panelSettingsKey('alice'), JSON.stringify({ notesView: 'table' }));
    expect(readNotesView('alice')).toBeNull();
  });

  it('stores the last board id per user and project and clears it with null', () => {
    expect(lastBoardKey('alice', 'p1')).toBe('agentic:v1:alice:last-board:p1');
    expect(readLastBoardId('alice', 'p1')).toBeNull();

    writeLastBoardId('alice', 'p1', 'b2');
    writeLastBoardId('alice', 'p2', 'b9');
    expect(localStorage.getItem('agentic:v1:alice:last-board:p1')).toBe('b2');
    expect(readLastBoardId('alice', 'p1')).toBe('b2');
    expect(readLastBoardId('alice', 'p2')).toBe('b9');

    writeLastBoardId('alice', 'p1', 'b3');
    expect(readLastBoardId('alice', 'p1')).toBe('b3');

    writeLastBoardId('alice', 'p1', null);
    expect(localStorage.getItem('agentic:v1:alice:last-board:p1')).toBeNull();
    expect(readLastBoardId('alice', 'p1')).toBeNull();
    expect(readLastBoardId('alice', 'p2')).toBe('b9');

    writeLastBoardId('bob', 'p2', 'b7');
    expect(readLastBoardId('bob', 'p2')).toBe('b7');
    expect(readLastBoardId('alice', 'p2')).toBe('b9');
    expect(readLastBoardId('bob', 'p1')).toBeNull();
  });

  it('reads an empty last board value as absent', () => {
    localStorage.setItem(lastBoardKey('alice', 'p1'), '');
    expect(readLastBoardId('alice', 'p1')).toBeNull();
  });

  it('tolerates storage failures for the last board', () => {
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new Error('blocked');
    });
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('blocked');
    });
    vi.spyOn(Storage.prototype, 'removeItem').mockImplementation(() => {
      throw new Error('blocked');
    });
    expect(readLastBoardId('alice', 'p1')).toBeNull();
    expect(() => writeLastBoardId('alice', 'p1', 'b2')).not.toThrow();
    expect(() => writeLastBoardId('alice', 'p1', null)).not.toThrow();
  });
});

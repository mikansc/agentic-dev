import { readRecent, readSidebarCollapsed, removeRecent, touchRecent, writeSidebarCollapsed } from './preferences';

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
  });

  it('stores the sidebar state', () => {
    expect(readSidebarCollapsed('alice')).toBeNull();
    writeSidebarCollapsed('alice', true);
    expect(readSidebarCollapsed('alice')).toBe(true);
    writeSidebarCollapsed('alice', false);
    expect(readSidebarCollapsed('alice')).toBe(false);
  });
});

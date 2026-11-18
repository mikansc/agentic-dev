import { makeEpicSummary } from '../../test/utils';
import { activeEpics } from './epicFilter';

describe('activeEpics', () => {
  it('keeps only non-archived epics with at least one card', () => {
    const listed = activeEpics([
      makeEpicSummary({ id: 'archived', cards_total: 3, archived_at: '2026-10-20T10:00:00Z' }),
      makeEpicSummary({ id: 'empty', cards_total: 0 }),
      makeEpicSummary({ id: 'with-cards', cards_total: 2 }),
    ]);
    expect(listed.map((epic) => epic.id)).toEqual(['with-cards']);
  });

  it('orders the active epics from the most recently updated to the oldest', () => {
    const listed = activeEpics([
      makeEpicSummary({ id: 'old', cards_total: 1, updated_at: '2026-10-01T10:00:00Z' }),
      makeEpicSummary({ id: 'new', cards_total: 5, updated_at: '2026-10-20T10:00:00Z' }),
      makeEpicSummary({ id: 'middle', cards_total: 2, updated_at: '2026-10-10T10:00:00Z' }),
    ]);
    expect(listed.map((epic) => epic.id)).toEqual(['new', 'middle', 'old']);
  });

  it('does not mutate the list it receives', () => {
    const epics = [
      makeEpicSummary({ id: 'old', cards_total: 1, updated_at: '2026-10-01T10:00:00Z' }),
      makeEpicSummary({ id: 'new', cards_total: 1, updated_at: '2026-10-20T10:00:00Z' }),
    ];
    activeEpics(epics);
    expect(epics.map((epic) => epic.id)).toEqual(['old', 'new']);
  });

  it('returns an empty list when no epic qualifies', () => {
    expect(activeEpics([])).toEqual([]);
    expect(activeEpics([makeEpicSummary({ cards_total: 0 })])).toEqual([]);
  });
});

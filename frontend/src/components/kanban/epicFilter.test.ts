import { makeEpicSummary } from '../../test/factories';
import { activeEpics, groupEpicsByCompletion, searchEpics } from './epicFilter';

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

describe('searchEpics', () => {
  const billing = makeEpicSummary({ id: 'e1', title: 'Ação de cobrança' });
  const slack = makeEpicSummary({ id: 'e2', title: 'Melhorias no Slack' });
  const epics = [billing, slack];

  it('finds a fragment anywhere in the title, ignoring case and accents', () => {
    expect(searchEpics(epics, 'acao').map((epic) => epic.id)).toEqual(['e1']);
    expect(searchEpics(epics, 'AÇÃO').map((epic) => epic.id)).toEqual(['e1']);
    expect(searchEpics(epics, 'cobranca').map((epic) => epic.id)).toEqual(['e1']);
    expect(searchEpics(epics, 'melhorias').map((epic) => epic.id)).toEqual(['e2']);
  });

  it('finds a fragment at the beginning, middle or end of the title', () => {
    expect(searchEpics([billing], 'Ação').map((epic) => epic.id)).toEqual(['e1']);
    expect(searchEpics([billing], 'de cob').map((epic) => epic.id)).toEqual(['e1']);
    expect(searchEpics([billing], 'brança').map((epic) => epic.id)).toEqual(['e1']);
  });

  it('returns the whole list for an empty or whitespace-only term', () => {
    expect(searchEpics(epics, '')).toEqual(epics);
    expect(searchEpics(epics, '   ')).toEqual(epics);
  });

  it('returns an empty list when no title contains the term', () => {
    expect(searchEpics(epics, 'inexistente')).toEqual([]);
  });
});

describe('groupEpicsByCompletion', () => {
  it('splits completed epics from the others, keeping the order inside each group', () => {
    const { inProgress, completed } = groupEpicsByCompletion([
      makeEpicSummary({ id: 'a', status: 'completed' }),
      makeEpicSummary({ id: 'b', status: 'planning' }),
      makeEpicSummary({ id: 'c', status: 'completed' }),
      makeEpicSummary({ id: 'd', status: 'executing' }),
    ]);
    expect(inProgress.map((epic) => epic.id)).toEqual(['b', 'd']);
    expect(completed.map((epic) => epic.id)).toEqual(['a', 'c']);
  });
});

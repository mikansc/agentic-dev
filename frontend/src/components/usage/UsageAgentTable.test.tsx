import { screen, within } from '@testing-library/react';
import { renderWithProviders, setupUser } from '../../test/utils';
import { makeOriginTotals, makeUsageAgent } from '../../test/usage';
import { UsageAgentTable } from './UsageAgentTable';

let user: ReturnType<typeof setupUser>;

beforeEach(() => {
  user = setupUser();
});

describe('UsageAgentTable', () => {
  it('shows each agent with its project and expands its versions', async () => {
    renderWithProviders(
      <UsageAgentTable projectId="p1" agents={[makeUsageAgent(), makeUsageAgent({ key: 'd', agent_id: null, name: 'Old', deleted: true, no_data_runs: 2 })]} />,
    );
    const rows = screen.getAllByRole('row');
    expect(screen.getByRole('region', { name: 'Consumo por agente' })).toBeInTheDocument();
    expect(rows[1]).toHaveTextContent('Implementer · Alpha');
    expect(rows[1]).toHaveTextContent('US$ 7,10');
    expect(rows[2]).toHaveTextContent('Old · Alpha (excluído)');
    expect(within(rows[2]!).getAllByRole('cell').at(-1)).toHaveTextContent('2');

    const toggle = screen.getByRole('button', { name: 'Versões de Implementer · Alpha' });
    expect(toggle).toHaveAttribute('aria-expanded', 'false');
    await user.click(toggle);
    expect(toggle).toHaveAttribute('aria-expanded', 'true');
    const versions = screen.getByRole('table', { name: 'Versões de Implementer' });
    expect(versions.closest('td')).toHaveAttribute('colspan', '11');
    expect(versions.closest('td')).toHaveStyle({ backgroundColor: '#0d1015' });
    expect(within(versions).getAllByRole('row').map((r) => r.textContent)).toEqual([
      'VersãoRunsCusto médio',
      'v325US$ 0,16',
      'v215US$ 0,21',
    ]);
    // Rendering the table under the full suite contends with the other vmThreads workers; the
    // default 5 s is not enough on slower machines even though the test takes ~2 s alone.
  }, 15_000);

  it('shows Global when consolidated and project name when filtered for global agents', () => {
    renderWithProviders(
      <UsageAgentTable
        projectId="p1"
        agents={[
          makeUsageAgent({ key: 'g1', agent_id: 'g1', name: 'Shared Reviewer', project_id: null, project_name: null, is_global: true }),
          makeUsageAgent({ key: 'g2', agent_id: 'g2', name: 'Scoped Global', project_id: 'p1', project_name: 'Alpha', is_global: true }),
        ]}
      />,
    );
    const rows = screen.getAllByRole('row');
    expect(rows[1]).toHaveTextContent('Shared Reviewer · Global');
    expect(rows[2]).toHaveTextContent('Scoped Global · Alpha');
  });

  describe('agent edit link', () => {
    const AGENT_ID = '3f1c2a54-8d6e-4b7a-9c10-2e5f6a7b8c9d';

    it('links the agent name to its edit URL, outside the versions toggle', () => {
      renderWithProviders(
        <UsageAgentTable projectId="p1" agents={[makeUsageAgent({ agent_id: AGENT_ID })]} />,
      );
      const link = screen.getByRole('link', { name: 'Editar agente Implementer' });
      expect(link).toHaveAttribute('href', `/projects/p1/settings/agents?agent=${AGENT_ID}`);
      const toggle = screen.getByRole('button', { name: 'Versões de Implementer · Alpha' });
      expect(toggle).not.toContainElement(link);
      expect(link.closest('button')).toBeNull();
      expect(screen.getAllByRole('row')[1]).toHaveTextContent('Implementer · Alpha');
    });

    it('keeps deleted agents as plain text, even with an id', () => {
      renderWithProviders(
        <UsageAgentTable
          projectId="p1"
          agents={[makeUsageAgent({ key: 'd', agent_id: AGENT_ID, name: 'Old', deleted: true })]}
        />,
      );
      expect(screen.queryByRole('link')).not.toBeInTheDocument();
      expect(screen.getAllByRole('row')[1]).toHaveTextContent('Old · Alpha (excluído)');
    });

    it('keeps platform calls (no agent id) as plain text', () => {
      renderWithProviders(
        <UsageAgentTable projectId="p1" agents={[makeUsageAgent({ key: 'plat', agent_id: null, name: 'Plataforma' })]} />,
      );
      expect(screen.queryByRole('link')).not.toBeInTheDocument();
      expect(screen.getAllByRole('row')[1]).toHaveTextContent('Plataforma · Alpha');
    });
  });

  describe('tokens by origin', () => {
    const tokens = (total: number) => ({ input: total, output: 0, cache_read: 0, cache_write: 0, total });
    /** The three origin cells of the row of an agent, in column order. */
    const originCells = (name: string) => {
      const row = screen.getByRole('row', { name: new RegExp(name) });
      return within(row).getAllByRole('cell').slice(3, 6);
    };

    it('shows the main agent, the subagents and the unidentified tokens apart, each under its header', () => {
      renderWithProviders(
        <UsageAgentTable
          projectId="p1"
          agents={[
            makeUsageAgent({
              origin_split: makeOriginTotals({
                main: tokens(3000),
                subagent: tokens(1200),
                unidentified: tokens(450),
                unidentified_calls: 2,
              }),
            }),
          ]}
        />,
      );
      expect(screen.getAllByRole('columnheader').map((h) => h.textContent)).toEqual(
        expect.arrayContaining(['Agente principal', 'Subagentes', 'Origem não identificada']),
      );
      expect(originCells('Implementer').map((c) => c.textContent)).toEqual(['3 mil', '1,2 mil', '450']);
    });

    it('shows a dash for main and subagents, and everything as unidentified, when no call has an origin', () => {
      renderWithProviders(
        <UsageAgentTable
          projectId="p1"
          agents={[
            makeUsageAgent({
              origin_split: makeOriginTotals({ main: null, subagent: null, unidentified: tokens(4000), unidentified_calls: 40 }),
            }),
          ]}
        />,
      );
      expect(originCells('Implementer').map((c) => c.textContent)).toEqual(['—', '—', '4 mil']);
    });

    it('keeps a real zero apart from the dash', () => {
      renderWithProviders(
        <UsageAgentTable projectId="p1" agents={[makeUsageAgent({ origin_split: makeOriginTotals({ main: tokens(3000), subagent: tokens(0) }) })]} />,
      );
      expect(originCells('Implementer').map((c) => c.textContent)).toEqual(['3 mil', '0', '0']);
    });

    it('leaves the three cells empty for a row with no call that can be split', () => {
      renderWithProviders(<UsageAgentTable projectId="p1" agents={[makeUsageAgent({ name: 'Platform', origin_split: null })]} />);
      expect(originCells('Platform').map((c) => c.textContent)).toEqual(['—', '—', '—']);
    });

    it('marks the main agent cell as partial only when a call hit the step cap, and keeps the cost per call', () => {
      renderWithProviders(
        <UsageAgentTable
          projectId="p1"
          agents={[
            makeUsageAgent({ origin_split: makeOriginTotals({ partial_calls: 1 }) }),
            makeUsageAgent({ key: 'b', agent_id: 'b', name: 'Reviewer', origin_split: makeOriginTotals() }),
          ]}
        />,
      );
      expect(within(originCells('Implementer')[0]!).getByText('parcial')).toBeInTheDocument();
      expect(within(originCells('Reviewer')[0]!).queryByText('parcial')).not.toBeInTheDocument();
      // The dollar value stays the call's: the split adds no US$ per origin.
      expect(screen.getByRole('row', { name: /Implementer/ })).toHaveTextContent('US$ 7,10');
    });
  });
});

import { screen, within } from '@testing-library/react';
import { renderWithProviders, setupUser } from '../../test/utils';
import { makeUsageAgent } from '../../test/usage';
import { UsageAgentTable } from './UsageAgentTable';

let user: ReturnType<typeof setupUser>;

beforeEach(() => {
  user = setupUser();
});

describe('UsageAgentTable', () => {
  it('shows each agent with its project and expands its versions', async () => {
    renderWithProviders(
      <UsageAgentTable agents={[makeUsageAgent(), makeUsageAgent({ key: 'd', agent_id: null, name: 'Old', deleted: true, no_data_runs: 2 })]} />,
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
    expect(versions.closest('td')).toHaveAttribute('colspan', '8');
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
});

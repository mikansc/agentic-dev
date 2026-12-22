import { screen, within } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { makeModelUsage } from '../../test/factories';
import { renderWithProviders } from '../../test/utils';
import { ModelUsageList } from './ModelUsageList';

describe('ModelUsageList', () => {
  it('groups the agents by project, keeping the order of the API', () => {
    renderWithProviders(
      <ModelUsageList
        usages={[
          makeModelUsage({ project_id: 'p1', project_name: 'Alpha', agent_id: 'a1', agent_name: 'Dev' }),
          makeModelUsage({ project_id: 'p2', project_name: 'Beta', agent_id: 'a2', agent_name: 'Docs' }),
          makeModelUsage({ project_id: 'p1', project_name: 'Alpha', agent_id: 'a3', agent_name: 'Reviewer' }),
        ]}
      />,
    );

    const list = screen.getByRole('list', { name: 'Agentes afetados' });
    expect(within(list).getAllByRole('listitem').map((item) => item.textContent)).toEqual([
      'Alpha: Dev, Reviewer',
      'Beta: Docs',
    ]);
  });

  it('groups global agents under Globais when project_id and project_name are null', () => {
    renderWithProviders(
      <ModelUsageList
        usages={[
          makeModelUsage({ project_id: null, project_name: null, agent_id: 'g1', agent_name: 'GlobalDev' }),
          makeModelUsage({ project_id: null, project_name: null, agent_id: 'g2', agent_name: 'GlobalReviewer' }),
          makeModelUsage({ project_id: 'p1', project_name: 'Alpha', agent_id: 'a1', agent_name: 'LocalDev' }),
        ]}
      />,
    );

    const list = screen.getByRole('list', { name: 'Agentes afetados' });
    expect(within(list).getAllByRole('listitem').map((item) => item.textContent)).toEqual([
      'Globais: GlobalDev, GlobalReviewer',
      'Alpha: LocalDev',
    ]);
  });

  it('marks the agents that use the model as fallback, locals and Globais alike', () => {
    renderWithProviders(
      <ModelUsageList
        usages={[
          makeModelUsage({
            project_id: null,
            project_name: null,
            agent_id: 'g1',
            agent_name: 'GlobalBackup',
            role: 'fallback',
          }),
          makeModelUsage({ project_id: null, project_name: null, agent_id: 'g2', agent_name: 'GlobalDev' }),
          makeModelUsage({ project_id: 'p1', project_name: 'Alpha', agent_id: 'a1', agent_name: 'Dev' }),
          makeModelUsage({ project_id: 'p1', project_name: 'Alpha', agent_id: 'a1', agent_name: 'Dev', role: 'fallback' }),
        ]}
      />,
    );

    const list = screen.getByRole('list', { name: 'Agentes afetados' });
    expect(within(list).getAllByRole('listitem').map((item) => item.textContent)).toEqual([
      'Globais: GlobalBackup (fallback), GlobalDev',
      'Alpha: Dev, Dev (fallback)',
    ]);
  });

  it('renders nothing inside the list without usages', () => {
    renderWithProviders(<ModelUsageList usages={[]} />);

    expect(screen.getByRole('list', { name: 'Agentes afetados' })).toBeEmptyDOMElement();
  });
});

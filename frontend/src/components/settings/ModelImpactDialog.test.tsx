import { screen } from '@testing-library/react';
import { makeModelUsage } from '../../test/factories';
import { renderWithProviders } from '../../test/utils';
import type { CatalogModelUsage } from '../../types/api';
import { ModelImpactDialog } from './ModelImpactDialog';

function renderDialog(usages: CatalogModelUsage[], identifier: string | null = 'claude-sonnet-5') {
  return renderWithProviders(
    <ModelImpactDialog
      title="Sonnet"
      identifier={identifier}
      usages={usages}
      pending={false}
      onConfirm={vi.fn()}
      onCancel={vi.fn()}
    />,
  );
}

describe('ModelImpactDialog', () => {
  it('lists agents that use the model as fallback, grouping globals under Globais', () => {
    renderDialog([
      makeModelUsage({
        project_id: null,
        project_name: null,
        agent_id: 'g1',
        agent_name: 'GlobalBackup',
        role: 'fallback',
      }),
      makeModelUsage({ agent_id: 'a1', agent_name: 'Backup', role: 'fallback' }),
    ]);

    expect(screen.getByText('Esta alteração afeta 2 agentes em 1 projeto e globais.')).toBeInTheDocument();
    expect(screen.getAllByRole('listitem').map((item) => item.textContent)).toEqual([
      'Globais: GlobalBackup (fallback)',
      'Alpha: Backup (fallback)',
    ]);
    expect(
      screen.getByText(
        'Os agentes que usam este modelo como modelo de fallback passam a usar o identificador claude-sonnet-5 ' +
          'quando o fallback for acionado e têm a versão incrementada.',
      ),
    ).toBeInTheDocument();
    expect(screen.queryByText(/nas próximas execuções/)).not.toBeInTheDocument();
  });

  it('names both roles for a new provider profile when the model is primary for some and fallback for others', () => {
    renderDialog(
      [
        makeModelUsage({ agent_id: 'a1', agent_name: 'Dev' }),
        makeModelUsage({ agent_id: 'a2', agent_name: 'Backup', role: 'fallback' }),
      ],
      null,
    );

    expect(screen.getByRole('dialog', { name: 'Alterar o perfil de provedor de "Sonnet"' })).toBeInTheDocument();
    expect(
      screen.getByText(
        'Quem usa este modelo como modelo principal passa a executar com o novo perfil de provedor nas próximas ' +
          'execuções, quem o usa como fallback passa a executar com o novo perfil de provedor quando o fallback for ' +
          'acionado, e todos têm a versão incrementada.',
      ),
    ).toBeInTheDocument();
  });

  it('keeps the primary wording when every agent uses the model as primary', () => {
    renderDialog([makeModelUsage({ agent_id: 'a1', agent_name: 'Dev' })]);

    expect(
      screen.getByText(
        'Os agentes que usam este modelo como modelo principal passam a usar o identificador claude-sonnet-5 ' +
          'nas próximas execuções e têm a versão incrementada.',
      ),
    ).toBeInTheDocument();
    expect(screen.getAllByRole('listitem').map((item) => item.textContent)).toEqual(['Alpha: Dev']);
    expect(screen.queryByText(/fallback/)).not.toBeInTheDocument();
  });
});

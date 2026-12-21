import { screen } from '@testing-library/react';
import { makeProject } from '../../test/factories';
import { renderWithProviders, setupUser } from '../../test/utils';
import { DestinationSelector } from './DestinationSelector';

function renderSelector(overrides: Partial<Parameters<typeof DestinationSelector>[0]> = {}) {
  const onDestinationChange = vi.fn();
  const onTargetProjectChange = vi.fn();
  const onRetryProjects = vi.fn();
  renderWithProviders(
    <DestinationSelector
      destination="new"
      targetProjectId=""
      projects={undefined}
      projectsPending={false}
      projectsError={null}
      projectsFetching={false}
      onDestinationChange={onDestinationChange}
      onTargetProjectChange={onTargetProjectChange}
      onRetryProjects={onRetryProjects}
      {...overrides}
    />,
  );
  return { onDestinationChange, onTargetProjectChange, onRetryProjects };
}

describe('DestinationSelector', () => {
  it('defaults to Novo projeto without showing the project select', () => {
    renderSelector();

    expect(screen.getByRole('radio', { name: 'Novo projeto' })).toHaveAttribute('aria-checked', 'true');
    expect(screen.getByRole('radio', { name: 'Projeto existente' })).toHaveAttribute('aria-checked', 'false');
    expect(screen.queryByLabelText(/projeto existente/i)).not.toBeInTheDocument();
  });

  it('switches destination when clicking Projeto existente', async () => {
    const user = setupUser();
    const { onDestinationChange } = renderSelector();

    await user.click(screen.getByRole('radio', { name: 'Projeto existente' }));
    expect(onDestinationChange).toHaveBeenCalledWith('existing');
  });

  it('shows loading state when projects are pending', () => {
    renderSelector({ destination: 'existing', projectsPending: true });
    expect(screen.getByText('Carregando projetos…')).toBeInTheDocument();
  });

  it('offers manual retry when loading projects fails', async () => {
    const user = setupUser();
    const { onRetryProjects } = renderSelector({
      destination: 'existing',
      projectsError: new Error('Falha de rede'),
    });
    expect(screen.getByRole('alert')).toHaveTextContent('Falha de rede');
    await user.click(screen.getByRole('button', { name: /tentar de novo.*recarregar projetos/i }));
    expect(onRetryProjects).toHaveBeenCalledTimes(1);
  });

  it('shows empty state when no projects exist', () => {
    renderSelector({ destination: 'existing', projects: [] });
    expect(screen.getByText(/nenhum projeto cadastrado/i)).toBeInTheDocument();
  });

  it('renders project options and validation error when projects exist', async () => {
    const user = setupUser();
    const { onTargetProjectChange } = renderSelector({
      destination: 'existing',
      projects: [makeProject({ id: 'p-1', name: 'Plataforma' })],
      projectError: 'Selecione um projeto existente.',
    });
    const select = screen.getByLabelText(/projeto existente/i);
    await user.selectOptions(select, 'p-1');
    expect(onTargetProjectChange).toHaveBeenCalledWith('p-1');
    expect(screen.getByRole('alert')).toHaveTextContent('Selecione um projeto existente.');
  });
});

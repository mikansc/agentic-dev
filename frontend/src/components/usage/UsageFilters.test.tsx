import { fireEvent, screen, within } from '@testing-library/react';
import type { UsageEpicOption } from '../../hooks/useUsageEpics';
import type { UsageFilters as Filters } from '../../hooks/useUsageFilters';
import type { UsageAgentOption } from '../../types/api';
import { renderWithProviders, setupUser } from '../../test/utils';
import { UsageFilters } from './UsageFilters';

let user: ReturnType<typeof setupUser>;

beforeEach(() => {
  user = setupUser();
});

const filters = (overrides: Partial<Filters> = {}): Filters => ({
  period: '30d',
  from: '2026-10-01',
  to: '2026-10-30',
  agent: null,
  source: null,
  status: [],
  stage: null,
  state: [],
  sort: 'cost',
  order: 'desc',
  page: 0,
  epic: null,
  repository: null,
  ...overrides,
});

const agents: UsageAgentOption[] = [
  { key: 'g1', name: 'Shared Reviewer', project_id: null, project_name: null, is_global: true, deleted: false },
  { key: 'a1', name: 'Implementer', project_id: 'p1', project_name: 'Alpha', deleted: false },
  { key: 'deleted:p1:Old', name: 'Old', project_id: 'p1', project_name: 'Alpha', deleted: true },
];

const epics: UsageEpicOption[] = [
  { id: 'e1', title: 'Autenticação', archived: false },
  { id: 'e2', title: 'Legado', archived: true },
];

const render = (value: Filters = filters(), onChange = vi.fn()) => {
  renderWithProviders(<UsageFilters filters={value} agents={agents} epics={epics} onChange={onChange} />);
  return onChange;
};

describe('UsageFilters', () => {
  it('renders the period, agent, epic, source and status filters in a labelled search toolbar', () => {
    render();
    const bar = screen.getByRole('search', { name: 'Filtros de consumo' });
    expect(within(bar).getByRole('combobox', { name: 'Período' })).toHaveValue('30d');
    expect(within(bar).getByRole('combobox', { name: 'Agente' })).toHaveValue('');
    expect(within(bar).getByRole('combobox', { name: 'Épico' })).toHaveValue('');
    expect(within(bar).getByRole('combobox', { name: 'Origem' })).toHaveValue('');
    const status = within(bar).getByRole('group', { name: 'Status' });
    expect(within(status).getAllByRole('checkbox')).toHaveLength(3);
    expect(within(bar).getByRole('checkbox', { name: 'Sucesso' })).not.toBeChecked();
    expect(within(bar).queryByLabelText('De')).not.toBeInTheDocument();
  });

  it('shows the custom date range only when the period is custom', () => {
    render(filters({ period: 'custom', from: '2026-10-01', to: '2026-10-15' }));
    expect(screen.getByLabelText('De')).toHaveValue('2026-10-01');
    expect(screen.getByLabelText('Até')).toHaveValue('2026-10-15');
  });

  it('patches the period, keeping the shown range when a custom range starts', async () => {
    const onChange = render();
    await user.selectOptions(screen.getByRole('combobox', { name: 'Período' }), '7d');
    expect(onChange).toHaveBeenLastCalledWith({ period: '7d' });
    await user.selectOptions(screen.getByRole('combobox', { name: 'Período' }), 'custom');
    expect(onChange).toHaveBeenLastCalledWith({ period: 'custom', from: '2026-10-01', to: '2026-10-30' });
  });

  it('toggles a status, appending or removing it from the current selection', async () => {
    const onChange = render(filters({ status: ['failed'] }));
    await user.click(screen.getByRole('checkbox', { name: 'Sucesso' }));
    expect(onChange).toHaveBeenLastCalledWith({ status: ['failed', 'success'] });
    await user.click(screen.getByRole('checkbox', { name: 'Falha' }));
    expect(onChange).toHaveBeenLastCalledWith({ status: [] });
  });

  it('patches the agent, epic and source selections', async () => {
    const onChange = render();
    await user.selectOptions(screen.getByRole('combobox', { name: 'Agente' }), 'a1');
    expect(onChange).toHaveBeenLastCalledWith({ agent: 'a1' });
    await user.selectOptions(screen.getByRole('combobox', { name: 'Agente' }), '');
    expect(onChange).toHaveBeenLastCalledWith({ agent: null });

    await user.selectOptions(screen.getByRole('combobox', { name: 'Épico' }), 'e1');
    expect(onChange).toHaveBeenLastCalledWith({ epic: 'e1' });
    await user.selectOptions(screen.getByRole('combobox', { name: 'Épico' }), 'none');
    expect(onChange).toHaveBeenLastCalledWith({ epic: 'none' });
    await user.selectOptions(screen.getByRole('combobox', { name: 'Épico' }), '');
    expect(onChange).toHaveBeenLastCalledWith({ epic: null });

    await user.selectOptions(screen.getByRole('combobox', { name: 'Origem' }), 'backend');
    expect(onChange).toHaveBeenLastCalledWith({ source: 'backend' });
    await user.selectOptions(screen.getByRole('combobox', { name: 'Origem' }), '');
    expect(onChange).toHaveBeenLastCalledWith({ source: null });
  });

  it('lists active and archived epics, plus an epic from the URL missing from the list', () => {
    render(filters({ epic: 'missing' }));
    const epic = screen.getByRole('combobox', { name: 'Épico' });
    expect(within(epic).getAllByRole('option').map((o) => o.textContent)).toEqual([
      'Todos os épicos',
      'Sem épico',
      'Autenticação',
      'Legado (arquivado)',
      'Épico não encontrado',
    ]);
  });

  it('patches the custom range as the dates change', () => {
    const onChange = render(filters({ period: 'custom', from: '2026-10-01', to: '2026-10-15' }));
    fireEvent.change(screen.getByLabelText('De'), { target: { value: '2026-10-02' } });
    expect(onChange).toHaveBeenLastCalledWith({ from: '2026-10-02' });
    fireEvent.change(screen.getByLabelText('Até'), { target: { value: '2026-10-20' } });
    expect(onChange).toHaveBeenLastCalledWith({ to: '2026-10-20' });
  });

  it('renders global agent options as Name · Global', () => {
    render();
    const agentSelect = screen.getByRole('combobox', { name: 'Agente' });
    expect(within(agentSelect).getByRole('option', { name: 'Shared Reviewer · Global' })).toHaveValue('g1');
  });
});

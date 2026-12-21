import { useState } from 'react';
import { fireEvent, screen, within } from '@testing-library/react';
import type { FinishedFilterValues } from '../../hooks/useFinishedFilters';
import type { ArchivedCardFilters } from '../../types/api';
import { renderWithProviders, setupUser } from '../../test/utils';
import { FinishedFilters, INVERTED_RANGE_MESSAGE } from './FinishedFilters';

const EPIC_ACTIVE = '11111111-1111-4111-8111-111111111111';
const EPIC_ARCHIVED = '22222222-2222-4222-8222-222222222222';
const USER_ID = '33333333-3333-4333-8333-333333333333';
const UNKNOWN_ID = '44444444-4444-4444-8444-444444444444';

let user: ReturnType<typeof setupUser>;

beforeEach(() => {
  user = setupUser();
});

const values = (overrides: Partial<FinishedFilterValues> = {}): FinishedFilterValues => ({
  q: '',
  from: '',
  to: '',
  epic: null,
  user: null,
  ...overrides,
});

const options: ArchivedCardFilters = {
  epics: [
    { id: EPIC_ACTIVE, title: 'Autenticação', archived: false },
    { id: EPIC_ARCHIVED, title: 'Legado', archived: true },
  ],
  requesters: [{ id: USER_ID, name: 'Ana' }],
  has_unrequested: true,
};

function Controlled({
  initial,
  filterOptions,
  onChange,
}: {
  initial: Partial<FinishedFilterValues>;
  filterOptions: ArchivedCardFilters;
  onChange: (patch: Partial<FinishedFilterValues>) => void;
}) {
  const [filters, setFilters] = useState<FinishedFilterValues>(values(initial));
  return (
    <FinishedFilters
      filters={filters}
      options={filterOptions}
      onChange={(patch) => {
        onChange(patch);
        setFilters((previous) => ({ ...previous, ...patch }));
      }}
    />
  );
}

const render = (filterValues: Partial<FinishedFilterValues> = {}, filterOptions: ArchivedCardFilters = options) => {
  const onChange = vi.fn();
  renderWithProviders(<Controlled initial={filterValues} filterOptions={filterOptions} onChange={onChange} />);
  return onChange;
};

describe('FinishedFilters', () => {
  it('renders a labelled search toolbar with all five fields', () => {
    render();
    const bar = screen.getByRole('search', { name: 'Filtros de finalizados' });
    expect(within(bar).getByRole('searchbox', { name: 'Buscar' })).toBeInTheDocument();
    expect(within(bar).getByLabelText('De')).toBeInTheDocument();
    expect(within(bar).getByLabelText('Até')).toBeInTheDocument();
    expect(within(bar).getByRole('combobox', { name: 'Épico' })).toBeInTheDocument();
    expect(within(bar).getByRole('combobox', { name: 'Usuário' })).toBeInTheDocument();
  });

  it('lists Todos, the epics with finalized cards, Sem épico and an unknown UUID fallback', () => {
    render({ epic: UNKNOWN_ID });
    const epic = screen.getByRole('combobox', { name: 'Épico' });
    expect(within(epic).getAllByRole('option').map((option) => option.textContent)).toEqual([
      'Todos',
      'Autenticação',
      'Legado (arquivado)',
      'Sem épico (avulsos)',
      'Épico não encontrado',
    ]);
    expect(epic).toHaveValue(UNKNOWN_ID);
  });

  it('lists Todos, distinct requesters, Sem usuário only when has_unrequested and an unknown fallback', () => {
    render({ user: UNKNOWN_ID });
    const requester = screen.getByRole('combobox', { name: 'Usuário' });
    expect(within(requester).getAllByRole('option').map((option) => option.textContent)).toEqual([
      'Todos',
      'Ana',
      'Sem usuário',
      'Usuário não encontrado',
    ]);
    expect(requester).toHaveValue(UNKNOWN_ID);

    render({}, { ...options, has_unrequested: false });
    const withoutUnrequested = screen.getAllByRole('combobox', { name: 'Usuário' })[1]!;
    expect(within(withoutUnrequested).getAllByRole('option').map((option) => option.textContent)).toEqual([
      'Todos',
      'Ana',
    ]);
  });

  it('keeps Sem usuário selectable and selected for user=none while options are loading or failed', () => {
    renderWithProviders(<FinishedFilters filters={values({ user: 'none' })} onChange={vi.fn()} />);
    const requester = screen.getByRole('combobox', { name: 'Usuário' });
    expect(within(requester).getAllByRole('option').map((option) => option.textContent)).toEqual([
      'Todos',
      'Sem usuário',
    ]);
    expect(requester).toHaveValue('none');
  });

  it('keeps Sem usuário selected for user=none even when has_unrequested is false', () => {
    render({ user: 'none' }, { ...options, has_unrequested: false });
    const requester = screen.getByRole('combobox', { name: 'Usuário' });
    expect(within(requester).getAllByRole('option').map((option) => option.textContent)).toEqual([
      'Todos',
      'Ana',
      'Sem usuário',
    ]);
    expect(requester).toHaveValue('none');
  });

  it('limits the date fields with max and min and retains an inverted range', () => {
    render({ from: '2026-12-20', to: '2026-12-10' });
    const from = screen.getByLabelText('De');
    const to = screen.getByLabelText('Até');
    expect(from).toHaveValue('2026-12-20');
    expect(from).toHaveAttribute('max', '2026-12-10');
    expect(to).toHaveValue('2026-12-10');
    expect(to).toHaveAttribute('min', '2026-12-20');
  });

  it('shows the inverted-range message linked by aria-describedby to both date fields', () => {
    render({ from: '2026-12-20', to: '2026-12-10' });
    const message = screen.getByText(INVERTED_RANGE_MESSAGE);
    expect(message).toHaveAttribute('role', 'alert');
    for (const field of [screen.getByLabelText('De'), screen.getByLabelText('Até')]) {
      expect(field).toHaveAttribute('aria-invalid', 'true');
      expect(field).toHaveAttribute('aria-describedby', message.id);
    }
  });

  it('does not show the inverted-range message for a valid or single-sided period', () => {
    render({ from: '2026-12-10', to: '2026-12-20' });
    expect(screen.queryByText(INVERTED_RANGE_MESSAGE)).not.toBeInTheDocument();
    expect(screen.getByLabelText('De')).not.toHaveAttribute('aria-describedby');
  });

  it('patches the search term, the dates (including clearing) and the selects', async () => {
    const onChange = render();
    await user.type(screen.getByRole('searchbox', { name: 'Buscar' }), 'login');
    expect(onChange).toHaveBeenLastCalledWith({ q: 'login' });

    fireEvent.change(screen.getByLabelText('De'), { target: { value: '2026-12-01' } });
    expect(onChange).toHaveBeenLastCalledWith({ from: '2026-12-01' });
    fireEvent.change(screen.getByLabelText('De'), { target: { value: '' } });
    expect(onChange).toHaveBeenLastCalledWith({ from: '' });
    fireEvent.change(screen.getByLabelText('Até'), { target: { value: '2026-12-15' } });
    expect(onChange).toHaveBeenLastCalledWith({ to: '2026-12-15' });

    await user.selectOptions(screen.getByRole('combobox', { name: 'Épico' }), EPIC_ARCHIVED);
    expect(onChange).toHaveBeenLastCalledWith({ epic: EPIC_ARCHIVED });
    await user.selectOptions(screen.getByRole('combobox', { name: 'Épico' }), 'none');
    expect(onChange).toHaveBeenLastCalledWith({ epic: 'none' });
    await user.selectOptions(screen.getByRole('combobox', { name: 'Épico' }), '');
    expect(onChange).toHaveBeenLastCalledWith({ epic: null });

    await user.selectOptions(screen.getByRole('combobox', { name: 'Usuário' }), USER_ID);
    expect(onChange).toHaveBeenLastCalledWith({ user: USER_ID });
    await user.selectOptions(screen.getByRole('combobox', { name: 'Usuário' }), 'none');
    expect(onChange).toHaveBeenLastCalledWith({ user: 'none' });
    await user.selectOptions(screen.getByRole('combobox', { name: 'Usuário' }), '');
    expect(onChange).toHaveBeenLastCalledWith({ user: null });
  });

  it('degrades to the default options when the filters endpoint failed or is loading', () => {
    renderWithProviders(<FinishedFilters filters={values({ epic: UNKNOWN_ID })} onChange={vi.fn()} />);
    const epic = screen.getByRole('combobox', { name: 'Épico' });
    expect(within(epic).getAllByRole('option').map((option) => option.textContent)).toEqual([
      'Todos',
      'Sem épico (avulsos)',
      'Épico não encontrado',
    ]);
    expect(within(screen.getByRole('combobox', { name: 'Usuário' })).queryByText('Sem usuário')).not.toBeInTheDocument();
  });
});

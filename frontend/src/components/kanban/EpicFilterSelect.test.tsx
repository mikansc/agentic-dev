import { screen, within } from '@testing-library/react';
import { makeEpicSummary } from '../../test/factories';
import { renderWithProviders, setupUser } from '../../test/utils';
import type { EpicSummary } from '../../types/api';
import { EpicFilterSelect } from './EpicFilterSelect';

let user: ReturnType<typeof setupUser>;

beforeEach(() => {
  user = setupUser();
});

const auth = makeEpicSummary({ id: 'e1', title: 'Autenticação via GitHub' });
const billing = makeEpicSummary({ id: 'e2', title: 'Cobrança recorrente' });
const epics = [billing, auth];

function renderSelect(props: { epics?: EpicSummary[]; epicId?: string; title?: string } = {}) {
  const onSelect = vi.fn();
  renderWithProviders(
    <EpicFilterSelect epics={props.epics ?? epics} epicId={props.epicId} title={props.title ?? 'Todos'} onSelect={onSelect} />,
  );
  return onSelect;
}

describe('EpicFilterSelect', () => {
  afterEach(() => vi.restoreAllMocks());

  it('lists completed epics last, inside the "Concluídos" group', async () => {
    const done = makeEpicSummary({ id: 'e3', title: 'Onboarding', status: 'completed' });
    renderSelect({ epics: [done, billing, auth] });
    await user.click(screen.getByRole('button', { name: 'Épico: Todos os épicos' }));
    const list = screen.getByRole('listbox');
    expect(within(list).getAllByRole('option').map((item) => item.textContent?.trim())).toEqual([
      'Todos os épicos',
      'Cobrança recorrente',
      'Autenticação via GitHub',
      'Onboarding',
    ]);
    const group = within(list).getByRole('group', { name: 'Concluídos' });
    expect(within(group).getAllByRole('option').map((item) => item.textContent?.trim())).toEqual(['Onboarding']);
  });

  it('shows no "Concluídos" group when no epic is completed', async () => {
    renderSelect();
    await user.click(screen.getByRole('button', { name: 'Épico: Todos os épicos' }));
    expect(screen.queryByRole('group', { name: 'Concluídos' })).not.toBeInTheDocument();
  });

  it('shows the full label and opens "Todos os épicos" first, followed by the active epics', async () => {
    renderSelect();
    const trigger = screen.getByRole('button', { name: 'Épico: Todos os épicos' });
    expect(trigger).toHaveAttribute('aria-haspopup', 'listbox');
    expect(trigger).toHaveAttribute('aria-expanded', 'false');
    expect(trigger).toHaveAttribute('title', 'Todos os épicos');

    await user.click(trigger);
    expect(trigger).toHaveAttribute('aria-expanded', 'true');
    const list = screen.getByRole('listbox', { name: 'Épico: Todos os épicos' });
    expect(within(list).getAllByRole('option').map((item) => item.textContent?.trim())).toEqual([
      'Todos os épicos',
      'Cobrança recorrente',
      'Autenticação via GitHub',
    ]);
    expect(within(list).getByRole('option', { name: 'Todos os épicos' })).toHaveAttribute('aria-selected', 'true');
    expect(screen.getByRole('option', { name: 'Autenticação via GitHub' })).toHaveAttribute('aria-selected', 'false');
  });

  it('marks the filtered epic and shows its title on the trigger', async () => {
    renderSelect({ epicId: 'e1', title: auth.title });
    expect(screen.getByRole('button', { name: 'Épico: Autenticação via GitHub' })).toHaveAttribute('title', auth.title);
    await user.click(screen.getByRole('button', { name: 'Épico: Autenticação via GitHub' }));
    expect(screen.getByRole('option', { name: 'Autenticação via GitHub' })).toHaveAttribute('aria-selected', 'true');
    expect(screen.getByRole('option', { name: 'Todos os épicos' })).toHaveAttribute('aria-selected', 'false');
  });

  it('selects an epic and closes the menu', async () => {
    const onSelect = renderSelect();
    await user.click(screen.getByRole('button', { name: 'Épico: Todos os épicos' }));
    await user.click(screen.getByRole('option', { name: 'Cobrança recorrente' }));
    expect(onSelect).toHaveBeenCalledWith('e2');
    expect(screen.queryByRole('listbox')).not.toBeInTheDocument();
  });

  it('selects all epics with undefined', async () => {
    const onSelect = renderSelect({ epicId: 'e1', title: auth.title });
    await user.click(screen.getByRole('button', { name: 'Épico: Autenticação via GitHub' }));
    await user.click(screen.getByRole('option', { name: 'Todos os épicos' }));
    expect(onSelect).toHaveBeenCalledWith(undefined);
    expect(screen.queryByRole('listbox')).not.toBeInTheDocument();
  });

  it('closes on Escape, returning the focus to the trigger', async () => {
    renderSelect();
    const trigger = screen.getByRole('button', { name: 'Épico: Todos os épicos' });
    await user.click(trigger);
    await user.keyboard('{Escape}');
    expect(screen.queryByRole('listbox')).not.toBeInTheDocument();
    expect(trigger).toHaveFocus();
  });

  it('closes on a click outside', async () => {
    renderSelect();
    await user.click(screen.getByRole('button', { name: 'Épico: Todos os épicos' }));
    await user.click(document.body);
    expect(screen.queryByRole('listbox')).not.toBeInTheDocument();
  });

  it('closes on Tab', async () => {
    renderSelect();
    await user.click(screen.getByRole('button', { name: 'Épico: Todos os épicos' }));
    await user.keyboard('{Tab}');
    expect(screen.queryByRole('listbox')).not.toBeInTheDocument();
  });

  it('focuses the search field on open and moves the focus through the visible items, returning to the field', async () => {
    renderSelect();
    await user.click(screen.getByRole('button', { name: 'Épico: Todos os épicos' }));
    const search = screen.getByRole('searchbox');
    expect(search).toHaveAccessibleName('Buscar em Épico: Todos os épicos');
    expect(search).toHaveFocus();
    await user.keyboard('{ArrowDown}');
    expect(screen.getByRole('option', { name: 'Todos os épicos' })).toHaveFocus();
    await user.keyboard('{ArrowDown}');
    expect(screen.getByRole('option', { name: 'Cobrança recorrente' })).toHaveFocus();
    await user.keyboard('{ArrowDown}');
    expect(screen.getByRole('option', { name: 'Autenticação via GitHub' })).toHaveFocus();
    await user.keyboard('{ArrowDown}');
    expect(screen.getByRole('option', { name: 'Todos os épicos' })).toHaveFocus();
    await user.keyboard('{ArrowUp}');
    expect(search).toHaveFocus();
    await user.keyboard('{ArrowUp}');
    expect(screen.getByRole('option', { name: 'Autenticação via GitHub' })).toHaveFocus();
  });

  it('selects the focused item with Enter and Space', async () => {
    const onSelect = renderSelect();
    await user.click(screen.getByRole('button', { name: 'Épico: Todos os épicos' }));
    await user.keyboard('{ArrowDown}{ArrowDown}{Enter}');
    expect(onSelect).toHaveBeenCalledWith('e2');

    await user.click(screen.getByRole('button', { name: 'Épico: Todos os épicos' }));
    await user.keyboard('{ArrowDown}{ArrowDown}{ArrowDown}');
    await user.keyboard(' ');
    expect(onSelect).toHaveBeenLastCalledWith('e1');
  });

  it('filters the loaded list by title as the user types, without selecting anything', async () => {
    const onSelect = renderSelect();
    await user.click(screen.getByRole('button', { name: 'Épico: Todos os épicos' }));
    await user.type(screen.getByRole('searchbox'), 'cobr');
    expect(screen.getAllByRole('option').map((item) => item.textContent?.trim())).toEqual([
      'Todos os épicos',
      'Cobrança recorrente',
    ]);
    expect(screen.queryByRole('option', { name: 'Autenticação via GitHub' })).not.toBeInTheDocument();
    expect(onSelect).not.toHaveBeenCalled();
  });

  it('matches a fragment anywhere in the title, ignoring case and accents', async () => {
    const accented = makeEpicSummary({ id: 'e3', title: 'Ação de cobrança' });
    renderSelect({ epics: [billing, accented] });
    await user.click(screen.getByRole('button', { name: 'Épico: Todos os épicos' }));
    await user.type(screen.getByRole('searchbox'), 'acao');
    expect(screen.getAllByRole('option').map((item) => item.textContent?.trim())).toEqual([
      'Todos os épicos',
      'Ação de cobrança',
    ]);
  });

  it('shows "Nenhum épico encontrado" and keeps "Todos os épicos" visible when nothing matches', async () => {
    renderSelect();
    await user.click(screen.getByRole('button', { name: 'Épico: Todos os épicos' }));
    await user.type(screen.getByRole('searchbox'), 'inexistente');
    expect(screen.getByRole('status')).toHaveTextContent('Nenhum épico encontrado');
    expect(screen.getAllByRole('option').map((item) => item.textContent?.trim())).toEqual(['Todos os épicos']);
  });

  it('shows the whole list for a whitespace-only term', async () => {
    renderSelect();
    await user.click(screen.getByRole('button', { name: 'Épico: Todos os épicos' }));
    await user.type(screen.getByRole('searchbox'), '   ');
    expect(screen.getAllByRole('option').map((item) => item.textContent?.trim())).toEqual([
      'Todos os épicos',
      'Cobrança recorrente',
      'Autenticação via GitHub',
    ]);
    expect(screen.queryByRole('status')).not.toBeInTheDocument();
  });

  it('starts a fresh search each time it opens', async () => {
    renderSelect();
    const trigger = screen.getByRole('button', { name: 'Épico: Todos os épicos' });
    await user.click(trigger);
    await user.type(screen.getByRole('searchbox'), 'cobr');
    await user.keyboard('{Escape}');
    await user.click(trigger);
    expect(screen.getByRole('searchbox')).toHaveValue('');
    expect(screen.getAllByRole('option').map((item) => item.textContent?.trim())).toEqual([
      'Todos os épicos',
      'Cobrança recorrente',
      'Autenticação via GitHub',
    ]);
  });

  it('lists only "Todos os épicos" in a project without active epics', async () => {
    renderSelect({ epics: [] });
    await user.click(screen.getByRole('button', { name: 'Épico: Todos os épicos' }));
    expect(screen.getAllByRole('option').map((item) => item.textContent?.trim())).toEqual(['Todos os épicos']);
  });

  it('keeps a filtered epic that is no longer in the list, showing its title without listing it', async () => {
    renderSelect({ epics: [auth], epicId: 'gone', title: 'Épico antigo' });
    const trigger = screen.getByRole('button', { name: 'Épico: Épico antigo' });
    expect(trigger).toHaveTextContent('Épico antigo');
    expect(trigger).toHaveAttribute('title', 'Épico antigo');
    await user.click(trigger);
    expect(screen.queryByRole('option', { name: 'Épico antigo' })).not.toBeInTheDocument();
    expect(screen.getByRole('option', { name: 'Todos os épicos' })).toHaveAttribute('aria-selected', 'false');
  });

  it('keeps the 100+ character title in the text and the title attribute (the cut is CSS only)', async () => {
    const longTitle = 'Épico '.repeat(18).trim();
    expect(longTitle.length).toBeGreaterThan(100);
    renderSelect({ epics: [makeEpicSummary({ id: 'e9', title: longTitle })], epicId: 'e9', title: longTitle });
    const trigger = screen.getByRole('button', { name: `Épico: ${longTitle}` });
    expect(trigger).toHaveAttribute('title', longTitle);
    expect(trigger).toHaveTextContent(longTitle);
  });
});

import { screen, within } from '@testing-library/react';
import { makeEpicSummary, renderWithProviders, setupUser } from '../../test/utils';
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

  it('shows the full label and opens "Todos os épicos" first, followed by the active epics', async () => {
    renderSelect();
    const trigger = screen.getByRole('button', { name: 'Épico: Todos' });
    expect(trigger).toHaveAttribute('aria-haspopup', 'menu');
    expect(trigger).toHaveAttribute('aria-expanded', 'false');
    expect(trigger).toHaveAttribute('title', 'Todos');

    await user.click(trigger);
    expect(trigger).toHaveAttribute('aria-expanded', 'true');
    const menu = screen.getByRole('menu', { name: 'Épicos' });
    expect(within(menu).getAllByRole('menuitem').map((item) => item.textContent?.trim())).toEqual([
      'Todos os épicos',
      'Cobrança recorrente',
      'Autenticação via GitHub',
    ]);
    expect(within(menu).getByRole('menuitem', { name: 'Todos os épicos' })).toHaveAttribute('aria-current', 'true');
    expect(screen.getByRole('menuitem', { name: 'Autenticação via GitHub' })).not.toHaveAttribute('aria-current');
  });

  it('marks the filtered epic and shows its title on the trigger', async () => {
    renderSelect({ epicId: 'e1', title: auth.title });
    expect(screen.getByRole('button', { name: 'Épico: Autenticação via GitHub' })).toHaveAttribute('title', auth.title);
    await user.click(screen.getByRole('button', { name: 'Épico: Autenticação via GitHub' }));
    expect(screen.getByRole('menuitem', { name: 'Autenticação via GitHub' })).toHaveAttribute('aria-current', 'true');
    expect(screen.getByRole('menuitem', { name: 'Todos os épicos' })).not.toHaveAttribute('aria-current');
  });

  it('selects an epic and closes the menu', async () => {
    const onSelect = renderSelect();
    await user.click(screen.getByRole('button', { name: 'Épico: Todos' }));
    await user.click(screen.getByRole('menuitem', { name: 'Cobrança recorrente' }));
    expect(onSelect).toHaveBeenCalledWith('e2');
    expect(screen.queryByRole('menu')).not.toBeInTheDocument();
  });

  it('selects all epics with undefined', async () => {
    const onSelect = renderSelect({ epicId: 'e1', title: auth.title });
    await user.click(screen.getByRole('button', { name: 'Épico: Autenticação via GitHub' }));
    await user.click(screen.getByRole('menuitem', { name: 'Todos os épicos' }));
    expect(onSelect).toHaveBeenCalledWith(undefined);
    expect(screen.queryByRole('menu')).not.toBeInTheDocument();
  });

  it('closes on Escape, returning the focus to the trigger', async () => {
    renderSelect();
    const trigger = screen.getByRole('button', { name: 'Épico: Todos' });
    await user.click(trigger);
    await user.keyboard('{Escape}');
    expect(screen.queryByRole('menu')).not.toBeInTheDocument();
    expect(trigger).toHaveFocus();
  });

  it('closes on a click outside', async () => {
    renderSelect();
    await user.click(screen.getByRole('button', { name: 'Épico: Todos' }));
    await user.click(document.body);
    expect(screen.queryByRole('menu')).not.toBeInTheDocument();
  });

  it('closes on Tab', async () => {
    renderSelect();
    await user.click(screen.getByRole('button', { name: 'Épico: Todos' }));
    await user.keyboard('{Tab}');
    expect(screen.queryByRole('menu')).not.toBeInTheDocument();
  });

  it('focuses the search field on open and moves the focus through the visible items, returning to the field', async () => {
    renderSelect();
    await user.click(screen.getByRole('button', { name: 'Épico: Todos' }));
    const search = screen.getByRole('searchbox', { name: 'Buscar épico' });
    expect(search).toHaveFocus();
    await user.keyboard('{ArrowDown}');
    expect(screen.getByRole('menuitem', { name: 'Todos os épicos' })).toHaveFocus();
    await user.keyboard('{ArrowDown}');
    expect(screen.getByRole('menuitem', { name: 'Cobrança recorrente' })).toHaveFocus();
    await user.keyboard('{ArrowDown}');
    expect(screen.getByRole('menuitem', { name: 'Autenticação via GitHub' })).toHaveFocus();
    await user.keyboard('{ArrowDown}');
    expect(screen.getByRole('menuitem', { name: 'Todos os épicos' })).toHaveFocus();
    await user.keyboard('{ArrowUp}');
    expect(search).toHaveFocus();
    await user.keyboard('{ArrowUp}');
    expect(screen.getByRole('menuitem', { name: 'Autenticação via GitHub' })).toHaveFocus();
  });

  it('selects the focused item with Enter and Space', async () => {
    const onSelect = renderSelect();
    await user.click(screen.getByRole('button', { name: 'Épico: Todos' }));
    await user.keyboard('{ArrowDown}{ArrowDown}{Enter}');
    expect(onSelect).toHaveBeenCalledWith('e2');

    await user.click(screen.getByRole('button', { name: 'Épico: Todos' }));
    await user.keyboard('{ArrowDown}{ArrowDown}{ArrowDown}');
    await user.keyboard(' ');
    expect(onSelect).toHaveBeenLastCalledWith('e1');
  });

  it('filters the loaded list by title as the user types, without selecting anything', async () => {
    const onSelect = renderSelect();
    await user.click(screen.getByRole('button', { name: 'Épico: Todos' }));
    await user.type(screen.getByRole('searchbox', { name: 'Buscar épico' }), 'cobr');
    expect(screen.getAllByRole('menuitem').map((item) => item.textContent?.trim())).toEqual([
      'Todos os épicos',
      'Cobrança recorrente',
    ]);
    expect(screen.queryByRole('menuitem', { name: 'Autenticação via GitHub' })).not.toBeInTheDocument();
    expect(onSelect).not.toHaveBeenCalled();
  });

  it('matches a fragment anywhere in the title, ignoring case and accents', async () => {
    const accented = makeEpicSummary({ id: 'e3', title: 'Ação de cobrança' });
    renderSelect({ epics: [billing, accented] });
    await user.click(screen.getByRole('button', { name: 'Épico: Todos' }));
    const search = screen.getByRole('searchbox', { name: 'Buscar épico' });
    await user.type(search, 'acao');
    expect(screen.getAllByRole('menuitem').map((item) => item.textContent?.trim())).toEqual([
      'Todos os épicos',
      'Ação de cobrança',
    ]);
  });

  it('shows "Nenhum épico encontrado" and keeps "Todos os épicos" visible when nothing matches', async () => {
    renderSelect();
    await user.click(screen.getByRole('button', { name: 'Épico: Todos' }));
    await user.type(screen.getByRole('searchbox', { name: 'Buscar épico' }), 'inexistente');
    expect(screen.getByRole('status')).toHaveTextContent('Nenhum épico encontrado');
    expect(screen.getAllByRole('menuitem').map((item) => item.textContent?.trim())).toEqual(['Todos os épicos']);
  });

  it('shows the whole list for a whitespace-only term', async () => {
    renderSelect();
    await user.click(screen.getByRole('button', { name: 'Épico: Todos' }));
    await user.type(screen.getByRole('searchbox', { name: 'Buscar épico' }), '   ');
    expect(screen.getAllByRole('menuitem').map((item) => item.textContent?.trim())).toEqual([
      'Todos os épicos',
      'Cobrança recorrente',
      'Autenticação via GitHub',
    ]);
    expect(screen.queryByRole('status')).not.toBeInTheDocument();
  });

  it('starts a fresh search each time it opens', async () => {
    renderSelect();
    const trigger = screen.getByRole('button', { name: 'Épico: Todos' });
    await user.click(trigger);
    await user.type(screen.getByRole('searchbox', { name: 'Buscar épico' }), 'cobr');
    await user.keyboard('{Escape}');
    await user.click(trigger);
    expect(screen.getByRole('searchbox', { name: 'Buscar épico' })).toHaveValue('');
    expect(screen.getAllByRole('menuitem').map((item) => item.textContent?.trim())).toEqual([
      'Todos os épicos',
      'Cobrança recorrente',
      'Autenticação via GitHub',
    ]);
  });

  it('lists only "Todos os épicos" in a project without active epics', async () => {
    renderSelect({ epics: [] });
    await user.click(screen.getByRole('button', { name: 'Épico: Todos' }));
    expect(screen.getAllByRole('menuitem').map((item) => item.textContent?.trim())).toEqual(['Todos os épicos']);
  });

  it('keeps a filtered epic that is no longer in the list, showing its title without listing it', async () => {
    renderSelect({ epics: [auth], epicId: 'gone', title: 'Épico antigo' });
    expect(screen.getByRole('button', { name: 'Épico: Épico antigo' })).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Épico: Épico antigo' }));
    expect(screen.queryByRole('menuitem', { name: 'Épico antigo' })).not.toBeInTheDocument();
    expect(screen.getByRole('menuitem', { name: 'Todos os épicos' })).not.toHaveAttribute('aria-current');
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

import { screen, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { renderWithProviders, setupUser } from '../../test/utils';
import { makeAgentActionsCatalog } from '../../test/factories';
import type { AgentActionGroup, ContextManifest } from '../../types/api';
import { AgentGroupActionsModal } from './AgentGroupActionsModal';
import { defaultManifest } from './contextManifest';

let user: ReturnType<typeof setupUser>;
beforeEach(() => {
  user = setupUser();
});

const catalog = makeAgentActionsCatalog({
  groups: [
    { id: 'consulta', label: 'Consulta', actions: ['get_card', 'list_epics'] },
    { id: 'cards', label: 'Cards', actions: ['create_card', 'update_card', 'archive_card', 'move_card', 'rename_card'] },
  ],
  reads: { get_card: ['card', 'handoff'], list_epics: ['epic'] },
});
const consulta = catalog.groups[0] as AgentActionGroup;
const cards = catalog.groups[1] as AgentActionGroup;

function noCard(): ContextManifest {
  const manifest = defaultManifest();
  return { ...manifest, read: { ...manifest.read, card: false } };
}

function renderModal(
  over: { group?: AgentActionGroup; actions?: string[]; declined?: string[]; manifest?: ContextManifest } = {},
) {
  const onConfirm = vi.fn();
  const onClose = vi.fn();
  const onSubmit = vi.fn((event: { preventDefault: () => void }) => event.preventDefault());
  const view = renderWithProviders(
    <form onSubmit={onSubmit}>
      <AgentGroupActionsModal
        group={over.group ?? cards}
        catalog={catalog}
        actions={over.actions ?? []}
        declinedActions={over.declined ?? []}
        manifest={over.manifest ?? defaultManifest()}
        onConfirm={onConfirm}
        onClose={onClose}
      />
    </form>,
  );
  return { onConfirm, onClose, onSubmit, unmount: view.unmount };
}

const box = (name: string) => screen.getByRole('checkbox', { name: new RegExp(name) });
const shownNames = () => screen.getAllByRole('checkbox').map((el) => el.closest('label')!.querySelector('code')!.textContent);

describe('AgentGroupActionsModal', () => {
  it('lists only the actions of the group, with the X/Y count, and focuses the search', () => {
    renderModal({ actions: ['create_card', 'get_card'] });

    expect(shownNames()).toEqual(['create_card', 'update_card', 'archive_card', 'move_card', 'rename_card']);
    expect(screen.queryByText('delete_idea_file')).toBeNull();
    expect(screen.getByText('1/5 ligadas')).toBeInTheDocument();
    expect(screen.getByRole('searchbox', { name: 'Buscar ações' })).toHaveFocus();
  });

  it('shows the sections the group reads in pt-BR, and omits the line when it reads none', () => {
    const { unmount } = renderModal({ group: consulta });
    expect(screen.getByText('Seções lidas pelo grupo: Card, Handoff, Épico.')).toBeInTheDocument();
    unmount();

    renderModal({ group: cards });
    expect(screen.queryByText(/Seções lidas/)).toBeNull();
  });

  it('confirms the draft in canonical order, declining the reviewed off actions and clearing the on ones', async () => {
    const { onConfirm, onClose } = renderModal({
      actions: ['update_card', 'get_card'],
      declined: ['move_card'],
    });

    await user.click(box('create_card'));
    await user.click(box('update_card'));
    await user.click(box('move_card'));
    await user.click(screen.getByRole('button', { name: 'Confirmar' }));

    expect(onConfirm).toHaveBeenCalledWith({
      actions: ['get_card', 'create_card', 'move_card'],
      declined: ['update_card'],
    });
    expect(onClose).toHaveBeenCalled();
  });

  it('confirming without touching anything reports no change', async () => {
    const { onConfirm, onClose } = renderModal({ actions: ['create_card'] });

    await user.click(screen.getByRole('button', { name: 'Confirmar' }));

    expect(onConfirm).not.toHaveBeenCalled();
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it('discards the draft with Cancelar, the X button and Escape, without confirming', async () => {
    for (const close of [
      () => user.click(screen.getByRole('button', { name: 'Cancelar' })),
      () => user.click(screen.getByRole('button', { name: 'Fechar' })),
      () => user.keyboard('{Escape}'),
    ]) {
      const { onConfirm, onClose, unmount } = renderModal({ actions: ['create_card'] });
      await user.click(box('update_card'));
      await close();
      expect(onClose).toHaveBeenCalledTimes(1);
      expect(onConfirm).not.toHaveBeenCalled();
      unmount();
    }
  });

  it('does not submit the surrounding form on Enter in the search', async () => {
    const { onSubmit } = renderModal();

    await user.type(screen.getByRole('searchbox', { name: 'Buscar ações' }), 'card{Enter}');

    expect(onSubmit).not.toHaveBeenCalled();
  });

  it('searches by action name and by section label, ignoring case and accents', async () => {
    renderModal({ group: consulta });
    const search = screen.getByRole('searchbox', { name: 'Buscar ações' });

    await user.type(search, 'EPICO');
    expect(shownNames()).toEqual(['list_epics']);
    await user.clear(search);
    await user.type(search, 'get_');
    expect(shownNames()).toEqual(['get_card']);
  });

  it('filters by on, off, active conflict and new, offering Novas only when there are new actions', async () => {
    const whole = renderModal({ actions: cards.actions });
    expect(screen.queryByRole('radio', { name: 'Novas' })).toBeNull();
    whole.unmount();

    renderModal({ actions: ['create_card'] });
    await user.click(screen.getByRole('radio', { name: 'Ligadas' }));
    expect(shownNames()).toEqual(['create_card']);
    await user.click(screen.getByRole('radio', { name: 'Desligadas' }));
    expect(shownNames()).toEqual(['update_card', 'archive_card', 'move_card', 'rename_card']);
    await user.click(screen.getByRole('radio', { name: 'Novas' }));
    expect(shownNames()).toEqual(['update_card', 'archive_card', 'move_card', 'rename_card']);
  });

  it('filters the actions in conflict with the manifest', async () => {
    renderModal({ group: consulta, actions: ['get_card', 'list_epics'], manifest: noCard() });

    await user.click(screen.getByRole('radio', { name: 'Em conflito' }));

    expect(shownNames()).toEqual(['get_card']);
  });

  it('shows an empty state that clears the search and the filter', async () => {
    renderModal({ actions: ['create_card'] });
    await user.type(screen.getByRole('searchbox', { name: 'Buscar ações' }), 'zzz');
    await user.click(screen.getByRole('radio', { name: 'Ligadas' }));

    expect(screen.getByText('Nenhuma ação encontrada.')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Limpar busca e filtros' }));

    expect(shownNames()).toHaveLength(5);
    expect(screen.getByRole('searchbox', { name: 'Buscar ações' })).toHaveValue('');
    expect(screen.getByRole('radio', { name: 'Todas' })).toBeChecked();
  });

  it('marks and unmarks the whole group without a filter', async () => {
    renderModal({ actions: ['create_card'] });

    await user.click(screen.getByRole('button', { name: 'Marcar todas' }));
    expect(screen.getByText('5/5 ligadas')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Desmarcar todas' }));
    expect(screen.getByText('0/5 ligadas')).toBeInTheDocument();
  });

  it('acts only on the shown actions when a search or filter is active', async () => {
    renderModal({ actions: ['create_card'] });
    await user.type(screen.getByRole('searchbox', { name: 'Buscar ações' }), '_card');
    await user.click(screen.getByRole('radio', { name: 'Desligadas' }));

    // update_card, archive_card, move_card, rename_card all contain "_card".
    expect(shownNames()).toHaveLength(4);
    await user.click(screen.getByRole('button', { name: 'Marcar 4 exibidas' }));
    expect(screen.getByText('5/5 ligadas')).toBeInTheDocument();

    await user.clear(screen.getByRole('searchbox', { name: 'Buscar ações' }));
    await user.type(screen.getByRole('searchbox', { name: 'Buscar ações' }), 'move');
    await user.click(screen.getByRole('radio', { name: 'Ligadas' }));
    await user.click(screen.getByRole('button', { name: 'Desmarcar 1 exibida' }));

    expect(screen.getByText('4/5 ligadas')).toBeInTheDocument();
  });

  it('highlights a live conflict strongly when on and discreetly when off, following the manifest', async () => {
    renderModal({ group: consulta, actions: ['get_card'], manifest: noCard() });

    const on = box('get_card').closest('label')!;
    expect(within(on).getByText('Lê card, excluída do contexto')).toBeInTheDocument();
    expect(screen.getByText('1 conflito ativo')).toBeInTheDocument();
    await user.click(box('get_card'));
    expect(within(on).getByText('Entrará em conflito se religada')).toBeInTheDocument();
    expect(screen.queryByText(/conflito ativo/)).toBeNull();
  });

  it('keeps the Nova · desligada mark until the member reviews the action', async () => {
    renderModal({ actions: ['create_card'], declined: ['update_card'] });

    expect(screen.getAllByText('Nova · desligada')).toHaveLength(3);
    expect(within(box('update_card').closest('label')!).queryByText('Nova · desligada')).toBeNull();
    await user.click(box('archive_card'));
    expect(screen.getAllByText('Nova · desligada')).toHaveLength(2);
  });

  it('never shows the mark in a group opened at 0/Y', () => {
    renderModal({ actions: [] });

    expect(screen.queryByText('Nova · desligada')).toBeNull();
    expect(screen.queryByRole('radio', { name: 'Novas' })).toBeNull();
  });

  it('records the unmarked actions as declined when a group opened at 0/Y is confirmed', async () => {
    const { onConfirm } = renderModal({ actions: [] });

    await user.click(box('create_card'));
    await user.click(screen.getByRole('button', { name: 'Confirmar' }));

    expect(onConfirm).toHaveBeenCalledWith({
      actions: ['create_card'],
      declined: ['update_card', 'archive_card', 'move_card', 'rename_card'],
    });
  });
});

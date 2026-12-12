import { screen, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { api } from '../../services/api';
import { makeCard, makeEpicSummary, renderWithProviders, setupUser } from '../../test/utils';
import { CardFormDialog } from './CardFormDialog';

let user: ReturnType<typeof setupUser>;

beforeEach(() => {
  user = setupUser();
});

afterEach(() => {
  vi.restoreAllMocks();
  localStorage.clear();
});

describe('CardFormDialog (create)', () => {
  it('gives the description a 20-row text area', async () => {
    vi.spyOn(api, 'listEpics').mockResolvedValue([]);
    renderWithProviders(<CardFormDialog projectId="p1" onClose={() => {}} />);

    expect(screen.getByLabelText(/descrição/i)).toHaveAttribute('rows', '20');
  });

  it('starts on the title and skips the disabled save button when cycling with Tab', async () => {
    vi.spyOn(api, 'listEpics').mockResolvedValue([]);
    renderWithProviders(<CardFormDialog projectId="p1" onClose={() => {}} />);

    expect(screen.getByLabelText(/título/i)).toHaveFocus();
    expect(screen.getByRole('button', { name: /salvar/i })).toBeDisabled();
    screen.getByRole('button', { name: 'Cancelar' }).focus();
    await user.tab();
    expect(screen.getByRole('button', { name: 'Fechar' })).toHaveFocus();
  });

  it('requires a non-blank title', async () => {
    vi.spyOn(api, 'listEpics').mockResolvedValue([]);
    renderWithProviders(<CardFormDialog projectId="p1" onClose={() => {}} />);

    const save = screen.getByRole('button', { name: /salvar/i });
    expect(save).toBeDisabled();
    await user.type(screen.getByLabelText(/título/i), '   ');
    expect(save).toBeDisabled();
  });

  it('creates a standalone card with the trimmed title', async () => {
    vi.spyOn(api, 'listEpics').mockResolvedValue([]);
    const create = vi.spyOn(api, 'createProjectCard').mockResolvedValue(makeCard({ epic_id: null }));
    const onClose = vi.fn();
    renderWithProviders(<CardFormDialog projectId="p1" onClose={onClose} />);

    await user.type(screen.getByLabelText(/título/i), '  Fix typo  ');
    await user.type(screen.getByLabelText(/descrição/i), 'README');
    await user.click(screen.getByRole('button', { name: /salvar/i }));

    expect(create).toHaveBeenCalledWith('p1', { title: 'Fix typo', description: 'README', type: 'task', epic_id: null });
    expect(onClose).toHaveBeenCalled();
  });

  it('starts as Tarefa and offers the four types in pt-BR', async () => {
    vi.spyOn(api, 'listEpics').mockResolvedValue([]);
    renderWithProviders(<CardFormDialog projectId="p1" onClose={() => {}} />);

    const select = screen.getByLabelText(/tipo/i);
    expect(select).toHaveValue('task');
    expect(within(select).getAllByRole('option').map((o) => o.textContent)).toEqual(['Tarefa', 'Épico', 'Bug', 'Estudo']);
  });

  it('creates the card with the chosen type', async () => {
    vi.spyOn(api, 'listEpics').mockResolvedValue([]);
    const create = vi.spyOn(api, 'createProjectCard').mockResolvedValue(makeCard({ type: 'bug', epic_id: null }));
    renderWithProviders(<CardFormDialog projectId="p1" onClose={() => {}} />);

    await user.type(screen.getByLabelText(/título/i), 'Corrigir login');
    await user.selectOptions(screen.getByLabelText(/tipo/i), 'bug');
    await user.click(screen.getByRole('button', { name: /salvar/i }));

    expect(create).toHaveBeenCalledWith('p1', { title: 'Corrigir login', description: '', type: 'bug', epic_id: null });
  });

  it('restores an in-progress new-card draft when reopened (FR-021)', async () => {
    vi.spyOn(api, 'listEpics').mockResolvedValue([]);
    const first = renderWithProviders(<CardFormDialog projectId="p1" boardId="b1" onClose={() => {}} />);
    await user.type(screen.getByLabelText(/título/i), 'Rascunho');
    first.unmount();
    renderWithProviders(<CardFormDialog projectId="p1" boardId="b1" onClose={() => {}} />);
    expect(screen.getByLabelText(/título/i)).toHaveValue('Rascunho');
  });

  it('keeps what was typed when the server refuses', async () => {
    vi.spyOn(api, 'listEpics').mockResolvedValue([]);
    vi.spyOn(api, 'createProjectCard').mockRejectedValue(new Error('Epic is archived and read-only'));
    const onClose = vi.fn();
    renderWithProviders(<CardFormDialog projectId="p1" onClose={onClose} />);

    await user.type(screen.getByLabelText(/título/i), 'Fix typo');
    await user.click(screen.getByRole('button', { name: /salvar/i }));

    expect(await screen.findByRole('alert')).toHaveTextContent('Epic is archived and read-only');
    expect(screen.getByLabelText(/título/i)).toHaveValue('Fix typo');
    expect(onClose).not.toHaveBeenCalled();
  });

  it('lists "Nenhum" and the active epics, and links the card to the chosen one', async () => {
    vi.spyOn(api, 'listEpics').mockResolvedValue([makeEpicSummary({ id: 'd1', title: 'Auth' }), makeEpicSummary({ id: 'd2', title: 'Billing' })]);
    const create = vi.spyOn(api, 'createProjectCard').mockResolvedValue(makeCard());
    renderWithProviders(<CardFormDialog projectId="p1" onClose={() => {}} />);

    const select = screen.getByLabelText(/épico/i);
    expect(select).toHaveValue('');
    expect(await screen.findByRole('option', { name: 'Billing' })).toBeInTheDocument();
    expect(within(select).getAllByRole('option').map((o) => o.textContent)).toEqual(['Nenhum', 'Auth', 'Billing']);

    await user.type(screen.getByLabelText(/título/i), 'Fix');
    await user.selectOptions(select, 'd2');
    await user.click(screen.getByRole('button', { name: /salvar/i }));
    expect(create).toHaveBeenCalledWith('p1', { title: 'Fix', description: '', type: 'task', epic_id: 'd2' });
  });
});

describe('CardFormDialog (edit)', () => {
  it('starts from the card and sends only what changed', async () => {
    vi.spyOn(api, 'listEpics').mockResolvedValue([makeEpicSummary({ id: 'd1', title: 'Auth' })]);
    const update = vi.spyOn(api, 'updateCard').mockResolvedValue(makeCard({ title: 'Renamed' }));
    const onClose = vi.fn();
    renderWithProviders(
      <CardFormDialog projectId="p1" card={makeCard({ title: 'Setup', description: 'Desc', epic_id: 'd1' })} onClose={onClose} />,
    );

    expect(screen.getByRole('heading', { name: 'Editar card' })).toBeInTheDocument();
    expect(screen.getByLabelText(/título/i)).toHaveValue('Setup');
    expect(screen.getByLabelText(/descrição/i)).toHaveValue('Desc');
    await screen.findByRole('option', { name: 'Auth' });
    expect(screen.getByLabelText(/épico/i)).toHaveValue('d1');

    await user.clear(screen.getByLabelText(/título/i));
    await user.type(screen.getByLabelText(/título/i), 'Renamed');
    await user.click(screen.getByRole('button', { name: /salvar/i }));
    expect(update).toHaveBeenCalledWith('card-1', { title: 'Renamed' });
    expect(onClose).toHaveBeenCalled();
  });

  it('unlinks the epic with null', async () => {
    vi.spyOn(api, 'listEpics').mockResolvedValue([makeEpicSummary({ id: 'd1', title: 'Auth' })]);
    const update = vi.spyOn(api, 'updateCard').mockResolvedValue(makeCard({ epic_id: null }));
    renderWithProviders(<CardFormDialog projectId="p1" card={makeCard({ epic_id: 'd1' })} onClose={() => {}} />);

    await screen.findByRole('option', { name: 'Auth' });
    await user.selectOptions(screen.getByLabelText(/épico/i), '');
    await user.click(screen.getByRole('button', { name: /salvar/i }));
    expect(update).toHaveBeenCalledWith('card-1', { epic_id: null });
  });

  it('changes the type together with the other fields in a single PATCH', async () => {
    vi.spyOn(api, 'listEpics').mockResolvedValue([]);
    const update = vi.spyOn(api, 'updateCard').mockResolvedValue(makeCard({ title: 'Renamed', type: 'bug' }));
    const onClose = vi.fn();
    renderWithProviders(
      <CardFormDialog projectId="p1" card={makeCard({ title: 'Setup', description: 'Desc', epic_id: null })} onClose={onClose} />,
    );

    expect(screen.getByLabelText(/tipo/i)).toHaveValue('task');
    await user.clear(screen.getByLabelText(/título/i));
    await user.type(screen.getByLabelText(/título/i), 'Renamed');
    await user.selectOptions(screen.getByLabelText(/tipo/i), 'bug');
    await user.click(screen.getByRole('button', { name: /salvar/i }));

    expect(update).toHaveBeenCalledTimes(1);
    expect(update).toHaveBeenCalledWith('card-1', { title: 'Renamed', type: 'bug' });
    expect(onClose).toHaveBeenCalled();
  });

  it('leaves the type out of the PATCH when it does not change', async () => {
    vi.spyOn(api, 'listEpics').mockResolvedValue([]);
    const update = vi.spyOn(api, 'updateCard').mockResolvedValue(makeCard({ title: 'Renamed', type: 'bug' }));
    renderWithProviders(
      <CardFormDialog projectId="p1" card={makeCard({ title: 'Setup', description: 'Desc', type: 'bug', epic_id: null })} onClose={() => {}} />,
    );

    expect(screen.getByLabelText(/tipo/i)).toHaveValue('bug');
    await user.clear(screen.getByLabelText(/título/i));
    await user.type(screen.getByLabelText(/título/i), 'Renamed');
    await user.click(screen.getByRole('button', { name: /salvar/i }));

    expect(update).toHaveBeenCalledWith('card-1', { title: 'Renamed' });
    expect(update.mock.calls[0]?.[1]).not.toHaveProperty('type');
  });

  it('shows when the card can no longer be edited', async () => {
    vi.spyOn(api, 'listEpics').mockResolvedValue([]);
    vi.spyOn(api, 'updateCard').mockRejectedValue(new Error('Only cards in Backlog can be edited or deleted'));
    renderWithProviders(<CardFormDialog projectId="p1" card={makeCard({ epic_id: null })} onClose={() => {}} />);

    await user.type(screen.getByLabelText(/título/i), '!');
    await user.click(screen.getByRole('button', { name: /salvar/i }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Only cards in Backlog');
  });
});

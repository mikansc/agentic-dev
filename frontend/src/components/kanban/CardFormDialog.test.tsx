import { screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { api } from '../../services/api';
import { makeCard, makeEpicSummary, renderWithProviders } from '../../test/utils';
import { CardFormDialog } from './CardFormDialog';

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
    await userEvent.tab();
    expect(screen.getByRole('button', { name: 'Fechar' })).toHaveFocus();
  });

  it('requires a non-blank title', async () => {
    vi.spyOn(api, 'listEpics').mockResolvedValue([]);
    renderWithProviders(<CardFormDialog projectId="p1" onClose={() => {}} />);

    const save = screen.getByRole('button', { name: /salvar/i });
    expect(save).toBeDisabled();
    await userEvent.type(screen.getByLabelText(/título/i), '   ');
    expect(save).toBeDisabled();
  });

  it('creates a standalone card with the trimmed title', async () => {
    vi.spyOn(api, 'listEpics').mockResolvedValue([]);
    const create = vi.spyOn(api, 'createProjectCard').mockResolvedValue(makeCard({ epic_id: null }));
    const onClose = vi.fn();
    renderWithProviders(<CardFormDialog projectId="p1" onClose={onClose} />);

    await userEvent.type(screen.getByLabelText(/título/i), '  Fix typo  ');
    await userEvent.type(screen.getByLabelText(/descrição/i), 'README');
    await userEvent.click(screen.getByRole('button', { name: /salvar/i }));

    expect(create).toHaveBeenCalledWith('p1', { title: 'Fix typo', description: 'README', epic_id: null });
    expect(onClose).toHaveBeenCalled();
  });

  it('restores an in-progress new-card draft when reopened (FR-021)', async () => {
    vi.spyOn(api, 'listEpics').mockResolvedValue([]);
    const first = renderWithProviders(<CardFormDialog projectId="p1" boardId="b1" onClose={() => {}} />);
    await userEvent.type(screen.getByLabelText(/título/i), 'Rascunho');
    first.unmount();
    renderWithProviders(<CardFormDialog projectId="p1" boardId="b1" onClose={() => {}} />);
    expect(screen.getByLabelText(/título/i)).toHaveValue('Rascunho');
  });

  it('keeps what was typed when the server refuses', async () => {
    vi.spyOn(api, 'listEpics').mockResolvedValue([]);
    vi.spyOn(api, 'createProjectCard').mockRejectedValue(new Error('Epic is archived and read-only'));
    const onClose = vi.fn();
    renderWithProviders(<CardFormDialog projectId="p1" onClose={onClose} />);

    await userEvent.type(screen.getByLabelText(/título/i), 'Fix typo');
    await userEvent.click(screen.getByRole('button', { name: /salvar/i }));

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
    expect(screen.getAllByRole('option').map((o) => o.textContent)).toEqual(['Nenhum', 'Auth', 'Billing']);

    await userEvent.type(screen.getByLabelText(/título/i), 'Fix');
    await userEvent.selectOptions(select, 'd2');
    await userEvent.click(screen.getByRole('button', { name: /salvar/i }));
    expect(create).toHaveBeenCalledWith('p1', { title: 'Fix', description: '', epic_id: 'd2' });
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

    await userEvent.clear(screen.getByLabelText(/título/i));
    await userEvent.type(screen.getByLabelText(/título/i), 'Renamed');
    await userEvent.click(screen.getByRole('button', { name: /salvar/i }));
    expect(update).toHaveBeenCalledWith('card-1', { title: 'Renamed' });
    expect(onClose).toHaveBeenCalled();
  });

  it('unlinks the epic with null', async () => {
    vi.spyOn(api, 'listEpics').mockResolvedValue([makeEpicSummary({ id: 'd1', title: 'Auth' })]);
    const update = vi.spyOn(api, 'updateCard').mockResolvedValue(makeCard({ epic_id: null }));
    renderWithProviders(<CardFormDialog projectId="p1" card={makeCard({ epic_id: 'd1' })} onClose={() => {}} />);

    await screen.findByRole('option', { name: 'Auth' });
    await userEvent.selectOptions(screen.getByLabelText(/épico/i), '');
    await userEvent.click(screen.getByRole('button', { name: /salvar/i }));
    expect(update).toHaveBeenCalledWith('card-1', { epic_id: null });
  });

  it('shows when the card can no longer be edited', async () => {
    vi.spyOn(api, 'listEpics').mockResolvedValue([]);
    vi.spyOn(api, 'updateCard').mockRejectedValue(new Error('Only cards in Backlog can be edited or deleted'));
    renderWithProviders(<CardFormDialog projectId="p1" card={makeCard({ epic_id: null })} onClose={() => {}} />);

    await userEvent.type(screen.getByLabelText(/título/i), '!');
    await userEvent.click(screen.getByRole('button', { name: /salvar/i }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Only cards in Backlog');
  });
});

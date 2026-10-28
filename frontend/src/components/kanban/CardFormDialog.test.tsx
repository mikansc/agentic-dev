import { screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { api } from '../../services/api';
import { makeCard, makeDelivery, renderWithProviders } from '../../test/utils';
import { CardFormDialog } from './CardFormDialog';

afterEach(() => vi.restoreAllMocks());

describe('CardFormDialog (create)', () => {
  it('requires a non-blank title', async () => {
    vi.spyOn(api, 'listDeliveries').mockResolvedValue([]);
    renderWithProviders(<CardFormDialog projectId="p1" onClose={() => {}} />);

    const save = screen.getByRole('button', { name: /salvar/i });
    expect(save).toBeDisabled();
    await userEvent.type(screen.getByLabelText(/título/i), '   ');
    expect(save).toBeDisabled();
  });

  it('creates a standalone card with the trimmed title', async () => {
    vi.spyOn(api, 'listDeliveries').mockResolvedValue([]);
    const create = vi.spyOn(api, 'createProjectCard').mockResolvedValue(makeCard({ delivery_id: null }));
    const onClose = vi.fn();
    renderWithProviders(<CardFormDialog projectId="p1" onClose={onClose} />);

    await userEvent.type(screen.getByLabelText(/título/i), '  Fix typo  ');
    await userEvent.type(screen.getByLabelText(/descrição/i), 'README');
    await userEvent.click(screen.getByRole('button', { name: /salvar/i }));

    expect(create).toHaveBeenCalledWith('p1', { title: 'Fix typo', description: 'README', delivery_id: null });
    expect(onClose).toHaveBeenCalled();
  });

  it('keeps what was typed when the server refuses', async () => {
    vi.spyOn(api, 'listDeliveries').mockResolvedValue([]);
    vi.spyOn(api, 'createProjectCard').mockRejectedValue(new Error('Delivery is archived and read-only'));
    const onClose = vi.fn();
    renderWithProviders(<CardFormDialog projectId="p1" onClose={onClose} />);

    await userEvent.type(screen.getByLabelText(/título/i), 'Fix typo');
    await userEvent.click(screen.getByRole('button', { name: /salvar/i }));

    expect(await screen.findByRole('alert')).toHaveTextContent('Delivery is archived and read-only');
    expect(screen.getByLabelText(/título/i)).toHaveValue('Fix typo');
    expect(onClose).not.toHaveBeenCalled();
  });

  it('lists "Nenhuma" and the active deliveries, and links the card to the chosen one', async () => {
    vi.spyOn(api, 'listDeliveries').mockResolvedValue([makeDelivery({ id: 'd1', title: 'Auth' }), makeDelivery({ id: 'd2', title: 'Billing' })]);
    const create = vi.spyOn(api, 'createProjectCard').mockResolvedValue(makeCard());
    renderWithProviders(<CardFormDialog projectId="p1" onClose={() => {}} />);

    const select = screen.getByLabelText(/entrega/i);
    expect(select).toHaveValue('');
    expect(await screen.findByRole('option', { name: 'Billing' })).toBeInTheDocument();
    expect(screen.getAllByRole('option').map((o) => o.textContent)).toEqual(['Nenhuma', 'Auth', 'Billing']);

    await userEvent.type(screen.getByLabelText(/título/i), 'Fix');
    await userEvent.selectOptions(select, 'd2');
    await userEvent.click(screen.getByRole('button', { name: /salvar/i }));
    expect(create).toHaveBeenCalledWith('p1', { title: 'Fix', description: '', delivery_id: 'd2' });
  });
});

describe('CardFormDialog (edit)', () => {
  it('starts from the card and sends only what changed', async () => {
    vi.spyOn(api, 'listDeliveries').mockResolvedValue([makeDelivery({ id: 'd1', title: 'Auth' })]);
    const update = vi.spyOn(api, 'updateCard').mockResolvedValue(makeCard({ title: 'Renamed' }));
    const onClose = vi.fn();
    renderWithProviders(
      <CardFormDialog projectId="p1" card={makeCard({ title: 'Setup', description: 'Desc', delivery_id: 'd1' })} onClose={onClose} />,
    );

    expect(screen.getByRole('heading', { name: 'Editar card' })).toBeInTheDocument();
    expect(screen.getByLabelText(/título/i)).toHaveValue('Setup');
    expect(screen.getByLabelText(/descrição/i)).toHaveValue('Desc');
    await screen.findByRole('option', { name: 'Auth' });
    expect(screen.getByLabelText(/entrega/i)).toHaveValue('d1');

    await userEvent.clear(screen.getByLabelText(/título/i));
    await userEvent.type(screen.getByLabelText(/título/i), 'Renamed');
    await userEvent.click(screen.getByRole('button', { name: /salvar/i }));
    expect(update).toHaveBeenCalledWith('card-1', { title: 'Renamed' });
    expect(onClose).toHaveBeenCalled();
  });

  it('unlinks the delivery with null', async () => {
    vi.spyOn(api, 'listDeliveries').mockResolvedValue([makeDelivery({ id: 'd1', title: 'Auth' })]);
    const update = vi.spyOn(api, 'updateCard').mockResolvedValue(makeCard({ delivery_id: null }));
    renderWithProviders(<CardFormDialog projectId="p1" card={makeCard({ delivery_id: 'd1' })} onClose={() => {}} />);

    await screen.findByRole('option', { name: 'Auth' });
    await userEvent.selectOptions(screen.getByLabelText(/entrega/i), '');
    await userEvent.click(screen.getByRole('button', { name: /salvar/i }));
    expect(update).toHaveBeenCalledWith('card-1', { delivery_id: null });
  });

  it('shows when the card can no longer be edited', async () => {
    vi.spyOn(api, 'listDeliveries').mockResolvedValue([]);
    vi.spyOn(api, 'updateCard').mockRejectedValue(new Error('Only cards in Backlog can be edited or deleted'));
    renderWithProviders(<CardFormDialog projectId="p1" card={makeCard({ delivery_id: null })} onClose={() => {}} />);

    await userEvent.type(screen.getByLabelText(/título/i), '!');
    await userEvent.click(screen.getByRole('button', { name: /salvar/i }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Only cards in Backlog');
  });
});

import { screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { api } from '../../services/api';
import { makeDelivery, renderWithProviders } from '../../test/utils';
import { DeleteDialog } from './DeleteDialog';

describe('DeleteDialog', () => {
  it('enables deletion only after the exact title is typed', async () => {
    const remove = vi.spyOn(api, 'deleteDelivery').mockResolvedValue(undefined);
    const onDeleted = vi.fn();
    renderWithProviders(<DeleteDialog delivery={makeDelivery({ title: 'Auth' })} onClose={() => {}} onDeleted={onDeleted} />);

    const submit = screen.getByRole('button', { name: /excluir definitivamente/i });
    const input = screen.getByLabelText(/digite o título/i);
    await userEvent.type(input, 'auth');
    expect(submit).toBeDisabled();
    await userEvent.clear(input);
    await userEvent.type(input, 'Auth');
    expect(submit).toBeEnabled();

    await userEvent.click(submit);
    expect(remove).toHaveBeenCalledWith('p1', 'd1', 'Auth');
    expect(onDeleted).toHaveBeenCalled();
  });
});

import { screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { api } from '../../services/api';
import { makeEpicSummary } from '../../test/factories';
import { renderWithProviders, setupUser } from '../../test/utils';
import { DeleteDialog } from './DeleteDialog';

let user: ReturnType<typeof setupUser>;

beforeEach(() => {
  user = setupUser();
});

describe('DeleteDialog', () => {
  it('enables deletion only after the exact title is typed', async () => {
    const remove = vi.spyOn(api, 'deleteEpic').mockResolvedValue(undefined);
    const onDeleted = vi.fn();
    renderWithProviders(<DeleteDialog epic={makeEpicSummary({ title: 'Auth' })} onClose={() => {}} onDeleted={onDeleted} />);

    const submit = screen.getByRole('button', { name: /excluir definitivamente/i });
    const input = screen.getByLabelText(/digite o título/i);
    await user.type(input, 'auth');
    expect(submit).toBeDisabled();
    await user.clear(input);
    await user.type(input, 'Auth');
    expect(submit).toBeEnabled();

    await user.click(submit);
    expect(remove).toHaveBeenCalledWith('p1', 'e1', 'Auth');
    expect(onDeleted).toHaveBeenCalled();
  });
});

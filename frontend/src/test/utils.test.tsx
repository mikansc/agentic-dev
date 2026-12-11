import { screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { renderWithProviders, setupUser } from './utils';

describe('setupUser', () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('turns off the user-event delay and forwards the other options', () => {
    const setup = vi.spyOn(userEvent, 'setup');
    const advanceTimers = vi.fn();

    setupUser({ advanceTimers });

    expect(setup).toHaveBeenCalledWith({ delay: null, advanceTimers });
  });

  it('interacts with the rendered tree', async () => {
    const user = setupUser();
    renderWithProviders(<input aria-label="Nome" />);

    await user.type(screen.getByRole('textbox', { name: 'Nome' }), 'Ana');

    expect(screen.getByRole('textbox', { name: 'Nome' })).toHaveValue('Ana');
  });
});

import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { makeEpic, renderWithProviders } from '../../test/utils';
import type { EpicStatus } from '../../types/api';
import { ProductTab } from './ProductTab';

const PRD = '# Login\n\n- RF-01';
const COPY = 'Copiar markdown do PRD';
const NOT_EDITABLE: EpicStatus[] = ['preparing', 'prepare_failed', 'executing', 'ready_for_merge', 'completed'];

describe('ProductTab', () => {
  let writeText: ReturnType<typeof vi.fn>;
  const original = Object.getOwnPropertyDescriptor(navigator, 'clipboard');

  // user-event installs its own clipboard stub on setup, so the mock goes in afterwards.
  function setupUser() {
    const user = userEvent.setup();
    Object.defineProperty(navigator, 'clipboard', { value: { writeText }, configurable: true });
    return user;
  }

  beforeEach(() => {
    writeText = vi.fn().mockResolvedValue(undefined);
  });

  afterEach(() => {
    if (original) Object.defineProperty(navigator, 'clipboard', original);
    else delete (navigator as { clipboard?: unknown }).clipboard;
  });

  it.each<EpicStatus>(['planning', ...NOT_EDITABLE])('shows the copy button for a %s epic with a PRD', (status) => {
    renderWithProviders(<ProductTab epic={makeEpic({ status, prd: PRD, archived_at: null })} />);
    expect(screen.getByRole('button', { name: COPY })).toBeInTheDocument();
  });

  it('copies the exact PRD and shows the feedback', async () => {
    const user = setupUser();
    renderWithProviders(<ProductTab epic={makeEpic({ status: 'executing', prd: PRD, archived_at: null })} />);
    await user.click(screen.getByRole('button', { name: COPY }));
    expect(writeText).toHaveBeenCalledWith(PRD);
    expect(await screen.findByRole('status')).toHaveTextContent('Copiado!');
  });

  it('hides the copy button when there is no PRD', () => {
    renderWithProviders(<ProductTab epic={makeEpic({ status: 'planning', prd: '', archived_at: null })} />);
    expect(screen.queryByRole('button', { name: COPY })).not.toBeInTheDocument();
    expect(screen.getByText('Este épico ainda não tem PRD.')).toBeInTheDocument();
  });

  it('hides the copy button while the PRD is being edited', async () => {
    const user = setupUser();
    renderWithProviders(<ProductTab epic={makeEpic({ status: 'planning', prd: PRD, archived_at: null })} />);
    await user.click(screen.getByRole('button', { name: /editar prd/i }));
    expect(screen.getByRole('textbox', { name: 'PRD' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: COPY })).not.toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Cancelar' }));
    expect(screen.getByRole('button', { name: COPY })).toBeInTheDocument();
  });

  it.each(NOT_EDITABLE)('offers copy but not edit for a %s epic', (status) => {
    renderWithProviders(<ProductTab epic={makeEpic({ status, prd: PRD, archived_at: null })} />);
    expect(screen.queryByRole('button', { name: /editar prd/i })).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: COPY })).toBeInTheDocument();
  });
});

describe('ProductTab with the product in review (recomeçar conversas, D6)', () => {
  it('keeps the approved PRD and leads back to the product conversation', () => {
    renderWithProviders(
      <ProductTab epic={makeEpic({ prd: PRD, product_in_review: true, source_idea_id: 'i1', archived_at: null })} />,
      { route: '/' },
    );
    const notice = screen.getByTestId('product-review-notice');
    expect(notice).toHaveTextContent(/produto em revisão/i);
    expect(within(notice).getByRole('link', { name: /voltar à conversa de produto/i })).toHaveAttribute(
      'href',
      '/projects/p1/discover/i1',
    );
    expect(screen.getByRole('heading', { name: 'Login' })).toBeInTheDocument();
  });

  it('shows no notice when the product is not in review', () => {
    renderWithProviders(<ProductTab epic={makeEpic({ prd: PRD, source_idea_id: 'i1' })} />, { route: '/' });
    expect(screen.queryByTestId('product-review-notice')).not.toBeInTheDocument();
  });
});

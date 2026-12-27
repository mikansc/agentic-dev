import { act, screen, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { renderWithProviders, setupUser } from '../../test/utils';
import { Toast, ToastProvider, useToast, type ToastContent } from './toast';

let user: ReturnType<typeof setupUser>;

beforeEach(() => {
  user = setupUser();
});

const content: ToastContent = {
  message: 'Card DEV-3 movido para o quadro Spec.',
  action: { label: 'Abrir card no destino', to: '/projects/p1/board?board=SPEC&card=DEV-3' },
};

function Trigger({ toast = content }: { toast?: ToastContent }) {
  const { showToast } = useToast();
  return (
    <button type="button" onClick={() => showToast(toast)}>
      Mostrar toast
    </button>
  );
}

afterEach(() => vi.useRealTimers());

describe('Toast', () => {
  it('shows the message, the action link and the close button (D12)', async () => {
    renderWithProviders(
      <ToastProvider>
        <Trigger />
      </ToastProvider>,
      { route: '/projects/p1/board' },
    );

    await user.click(screen.getByRole('button', { name: 'Mostrar toast' }));

    const toast = screen.getByTestId('toast');
    expect(toast).toHaveTextContent('Card DEV-3 movido para o quadro Spec.');
    expect(within(toast).getByRole('link', { name: 'Abrir card no destino' })).toHaveAttribute(
      'href',
      '/projects/p1/board?board=SPEC&card=DEV-3',
    );
    expect(within(toast).getByRole('button', { name: 'Fechar toast' })).toBeInTheDocument();
  });

  it('stays visible until the close button is pressed (D7)', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    renderWithProviders(
      <ToastProvider>
        <Trigger />
      </ToastProvider>,
    );

    act(() => screen.getByRole('button', { name: 'Mostrar toast' }).click());
    act(() => vi.advanceTimersByTime(60_000));
    expect(screen.getByTestId('toast')).toBeInTheDocument();

    vi.useRealTimers();
    await user.click(screen.getByRole('button', { name: 'Fechar toast' }));
    expect(screen.queryByTestId('toast')).not.toBeInTheDocument();
  });

  it('opens an external action in a new tab (SmartLink)', () => {
    renderWithProviders(
      <Toast
        toast={{ message: 'Documentação atualizada.', action: { label: 'Ver docs', to: 'https://example.com/docs' } }}
        onClose={() => {}}
      />,
    );

    const link = screen.getByRole('link', { name: 'Ver docs' });
    expect(link).toHaveAttribute('href', 'https://example.com/docs');
    expect(link).toHaveAttribute('target', '_blank');
    expect(link).toHaveAttribute('rel', 'noopener noreferrer');
  });

  it('shows the message alone when there is no action (D11)', () => {
    renderWithProviders(<Toast toast={{ message: 'Card DEV-3 movido para outro quadro.' }} onClose={() => {}} />);

    expect(screen.getByTestId('toast')).toHaveTextContent('DEV-3');
    expect(screen.queryByRole('link')).not.toBeInTheDocument();
  });
});

import { act, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { renderWithProviders } from '../../test/utils';
import { COPY_ERROR_MESSAGE } from '../ui';
import { COPY_FEEDBACK_MS, CopyMarkdownButton } from './CopyMarkdownButton';

const ERROR = COPY_ERROR_MESSAGE;
const RAW = '# Título\n\n- item  com espaços duplos\n- **negrito**\n\n';

function mockClipboard(value: unknown) {
  Object.defineProperty(navigator, 'clipboard', { value, configurable: true });
}

describe('CopyMarkdownButton', () => {
  let writeText: ReturnType<typeof vi.fn>;
  let clipboard: unknown;
  const original = Object.getOwnPropertyDescriptor(navigator, 'clipboard');

  // user-event installs its own clipboard stub on setup, so the mock goes in afterwards.
  function setupUser(options?: Parameters<typeof userEvent.setup>[0]) {
    const user = userEvent.setup(options);
    mockClipboard(clipboard);
    return user;
  }

  beforeEach(() => {
    writeText = vi.fn().mockResolvedValue(undefined);
    clipboard = { writeText };
    mockClipboard(clipboard);
  });

  afterEach(() => {
    vi.useRealTimers();
    if (original) Object.defineProperty(navigator, 'clipboard', original);
    else delete (navigator as { clipboard?: unknown }).clipboard;
  });

  it('renders with the default accessible name and accepts a custom label', () => {
    const { unmount } = renderWithProviders(<CopyMarkdownButton text="x" />);
    expect(screen.getByRole('button', { name: 'Copiar markdown do PRD' })).toHaveTextContent('Copiar markdown');
    unmount();
    renderWithProviders(<CopyMarkdownButton text="x" label="Copiar resumo" />);
    expect(screen.getByRole('button', { name: 'Copiar resumo' })).toBeInTheDocument();
  });

  it('copies the exact text once and shows the success feedback', async () => {
    const user = setupUser();
    renderWithProviders(<CopyMarkdownButton text={RAW} />);
    await user.click(screen.getByRole('button', { name: 'Copiar markdown do PRD' }));

    expect(writeText).toHaveBeenCalledTimes(1);
    expect(writeText).toHaveBeenCalledWith(RAW);
    expect(await screen.findByRole('status')).toHaveTextContent('Copiado!');
  });

  it('returns to the idle state after the feedback delay', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const user = setupUser({ advanceTimers: vi.advanceTimersByTime });
    renderWithProviders(<CopyMarkdownButton text={RAW} />);
    await user.click(screen.getByRole('button'));
    expect(await screen.findByText('Copiado!', { selector: 'button' })).toBeInTheDocument();

    act(() => {
      vi.advanceTimersByTime(COPY_FEEDBACK_MS);
    });
    expect(screen.queryByText('Copiado!')).not.toBeInTheDocument();
    expect(screen.getByRole('button')).toHaveTextContent('Copiar markdown');
  });

  it('shows an error when writeText rejects', async () => {
    writeText.mockRejectedValue(new Error('denied'));
    const user = setupUser();
    renderWithProviders(<CopyMarkdownButton text={RAW} />);
    await user.click(screen.getByRole('button'));
    expect(await screen.findByText(ERROR)).toBeInTheDocument();
    expect(screen.queryByText('Copiado!')).not.toBeInTheDocument();
  });

  it('shows an error without throwing when the clipboard API is missing', async () => {
    clipboard = undefined;
    const user = setupUser();
    renderWithProviders(<CopyMarkdownButton text={RAW} />);
    await user.click(screen.getByRole('button'));
    expect(await screen.findByText(ERROR)).toBeInTheDocument();
  });

  it('clears the error after the feedback delay', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    writeText.mockRejectedValue(new Error('denied'));
    const user = setupUser({ advanceTimers: vi.advanceTimersByTime });
    renderWithProviders(<CopyMarkdownButton text={RAW} />);
    await user.click(screen.getByRole('button'));
    expect(await screen.findByText(ERROR)).toBeInTheDocument();

    act(() => {
      vi.advanceTimersByTime(COPY_FEEDBACK_MS);
    });
    expect(screen.queryByText(ERROR)).not.toBeInTheDocument();
  });

  it('keeps a single notice and restarts the delay on a second click', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const user = setupUser({ advanceTimers: vi.advanceTimersByTime });
    renderWithProviders(<CopyMarkdownButton text={RAW} />);
    const button = screen.getByRole('button');
    await user.click(button);
    act(() => {
      vi.advanceTimersByTime(1000);
    });
    await user.click(button);
    expect(await screen.findAllByRole('status')).toHaveLength(1);

    act(() => {
      vi.advanceTimersByTime(COPY_FEEDBACK_MS - 500);
    });
    expect(screen.getByRole('status')).toHaveTextContent('Copiado!');
    act(() => {
      vi.advanceTimersByTime(500);
    });
    expect(screen.queryByText('Copiado!')).not.toBeInTheDocument();
  });

  it('copies with the keyboard', async () => {
    const user = setupUser();
    renderWithProviders(<CopyMarkdownButton text={RAW} />);
    await user.tab();
    expect(screen.getByRole('button')).toHaveFocus();
    await user.keyboard('{Enter}');
    expect(writeText).toHaveBeenCalledWith(RAW);
    expect(await screen.findByRole('status')).toHaveTextContent('Copiado!');
  });

  it('clears the pending timer on unmount', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const errors = vi.spyOn(console, 'error').mockImplementation(() => {});
    const user = setupUser({ advanceTimers: vi.advanceTimersByTime });
    const { unmount } = renderWithProviders(<CopyMarkdownButton text={RAW} />);
    await user.click(screen.getByRole('button'));
    await screen.findByRole('status');
    unmount();

    expect(() => vi.advanceTimersByTime(COPY_FEEDBACK_MS)).not.toThrow();
    expect(errors).not.toHaveBeenCalled();
    errors.mockRestore();
  });
});

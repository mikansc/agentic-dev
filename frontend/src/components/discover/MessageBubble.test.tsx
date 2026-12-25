import { screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { renderWithProviders, setupUser } from '../../test/utils';
import { makeIdeaMessage } from '../../test/factories';
import { MessageBubble } from './MessageBubble';

let user: ReturnType<typeof setupUser>;

beforeEach(() => {
  user = setupUser();
});

const error = makeIdeaMessage({ id: 'e1', seq: 2, author: 'system', kind: 'error', body: 'Runner desconectado' });
const retryTurnButton = () => screen.queryByRole('button', { name: /tentar novamente/i });
const restartButton = () => screen.queryByRole('button', { name: /recomeçar daqui/i });
const questions = makeIdeaMessage({
  id: 'q1',
  author: 'agent',
  kind: 'questions',
  body: 'Algumas dúvidas',
  payload: { questions: [], answered: false },
});

const contextLine = makeIdeaMessage({
  id: 'c1',
  seq: 2,
  author: 'system',
  kind: 'context',
  body: 'Contexto lido: 2 arquivos e 2 links',
  turn_id: null,
  payload: {
    files: [
      { id: 'f1', name: 'regras.md', char_count: 120 },
      { id: 'f2', name: 'glossario.md', char_count: 40 },
    ],
    links: [
      { id: 'l1', url: 'https://exemplo.com/pesquisa', title: 'Pesquisa' },
      { id: 'l2', url: 'javascript:alert(1)', title: null },
    ],
  },
});

describe('MessageBubble', () => {
  describe('context line', () => {
    it('lists the names of the files and the links, as a discreet system line without a chat bubble', () => {
      renderWithProviders(<MessageBubble message={contextLine} />);
      const line = screen.getByTestId('message-context');
      expect(line).toHaveTextContent('Contexto lido: 2 arquivos e 2 links');
      expect(line).toHaveTextContent('regras.md · glossario.md · Pesquisa · javascript:alert(1)');
      expect(screen.queryByTestId('message-text')).not.toBeInTheDocument();
    });

    it('opens the links in a new tab and never turns a non-http address into a link', () => {
      renderWithProviders(<MessageBubble message={contextLine} />);
      const link = screen.getByRole('link', { name: 'Pesquisa' });
      expect(link).toHaveAttribute('href', 'https://exemplo.com/pesquisa');
      expect(link).toHaveAttribute('target', '_blank');
      expect(link).toHaveAttribute('rel', 'noopener noreferrer');
      expect(screen.getAllByRole('link')).toHaveLength(1);
      expect(screen.getByText('javascript:alert(1)')).toBeInTheDocument();
    });

    it('shows the address when the link has no title and the summary alone when the payload is missing', () => {
      const untitled = makeIdeaMessage({
        author: 'system',
        kind: 'context',
        body: 'Contexto lido: 1 link',
        payload: { files: [], links: [{ id: 'l1', url: 'https://exemplo.com/a', title: null }] },
      });
      const { unmount } = renderWithProviders(<MessageBubble message={untitled} />);
      expect(screen.getByRole('link', { name: 'https://exemplo.com/a' })).toBeInTheDocument();
      unmount();
      renderWithProviders(<MessageBubble message={{ ...untitled, payload: null }} />);
      expect(screen.getByTestId('message-context')).toHaveTextContent(/^Contexto lido: 1 link$/);
      expect(screen.queryByRole('link')).not.toBeInTheDocument();
    });
  });

  it('renders a user body as Markdown only when markdownBody is set', () => {
    const mine = makeIdeaMessage({ id: 'u1', seq: 1, author: 'user', kind: 'text', body: '# Titulo\n\n- item' });
    const { unmount } = renderWithProviders(<MessageBubble message={mine} markdownBody />);
    expect(screen.getByRole('heading', { name: 'Titulo' })).toBeInTheDocument();
    expect(screen.getByRole('listitem')).toHaveTextContent('item');
    unmount();

    renderWithProviders(<MessageBubble message={mine} />);
    expect(screen.queryByRole('heading')).not.toBeInTheDocument();
    expect(screen.getByTestId('message-text')).toHaveTextContent('# Titulo');
  });

  it('keeps the single line breaks of a Markdown user body', () => {
    const mine = makeIdeaMessage({ id: 'u1', seq: 1, author: 'user', kind: 'text', body: 'Linha 1\nLinha 2' });
    renderWithProviders(<MessageBubble message={mine} markdownBody />);
    expect(screen.getByTestId('message-text').querySelectorAll('br')).toHaveLength(1);
  });

  it('offers "Tentar novamente" on the error of a retryable turn', async () => {
    const onRetryTurn = vi.fn();
    renderWithProviders(<MessageBubble message={error} canRetryTurn onRetryTurn={onRetryTurn} />);
    expect(screen.getByRole('alert')).toHaveTextContent('Runner desconectado');
    await user.click(retryTurnButton()!);
    expect(onRetryTurn).toHaveBeenCalledTimes(1);
  });

  it('offers "Tentar novamente" on the error of a failed close turn', async () => {
    const onRetryTurn = vi.fn();
    const closeError = makeIdeaMessage({
      id: 'e-close',
      seq: 4,
      author: 'system',
      kind: 'error',
      body: 'Resposta de fechamento inválida',
      turn_id: 'turn-close-1',
    });
    renderWithProviders(<MessageBubble message={closeError} canRetryTurn onRetryTurn={onRetryTurn} />);
    expect(screen.getByRole('alert')).toHaveTextContent('Resposta de fechamento inválida');
    await user.click(retryTurnButton()!);
    expect(onRetryTurn).toHaveBeenCalledTimes(1);
  });

  it('shows the error without the button when the turn cannot be retried', () => {
    renderWithProviders(<MessageBubble message={error} onRetryTurn={vi.fn()} />);
    expect(screen.getByRole('alert')).toHaveTextContent('Runner desconectado');
    expect(retryTurnButton()).not.toBeInTheDocument();
  });

  it('disables "Tentar novamente" while the retry is being sent', () => {
    renderWithProviders(<MessageBubble message={error} canRetryTurn onRetryTurn={vi.fn()} retryingTurn />);
    expect(retryTurnButton()).toBeDisabled();
  });

  it('keeps "Reenviar" on a failed user message', async () => {
    const onRetry = vi.fn();
    renderWithProviders(
      <MessageBubble message={makeIdeaMessage({ state: 'failed' })} canRetry onRetry={onRetry} canRetryTurn />,
    );
    expect(retryTurnButton()).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /reenviar/i }));
    expect(onRetry).toHaveBeenCalledTimes(1);
  });

  it.each([
    ['text', makeIdeaMessage({ id: 'a1', author: 'agent', kind: 'text', body: 'Resposta' })],
    ['questions', questions],
  ])('offers "Recomeçar daqui" on an agent %s reply', async (_kind, message) => {
    const onRestart = vi.fn();
    renderWithProviders(<MessageBubble message={message} onRestart={onRestart} />);
    await user.click(restartButton()!);
    expect(onRestart).toHaveBeenCalledTimes(1);
  });

  it.each([
    ['user text', makeIdeaMessage({ author: 'user', kind: 'text' })],
    ['user answers', makeIdeaMessage({ author: 'user', kind: 'answers' })],
    ['system error', error],
    ['system prd_status', makeIdeaMessage({ author: 'system', kind: 'prd_status', payload: { status: 'ready' } })],
    ['system context', contextLine],
  ])('never offers "Recomeçar daqui" on a %s message', (_kind, message) => {
    renderWithProviders(<MessageBubble message={message} onRestart={vi.fn()} />);
    expect(restartButton()).not.toBeInTheDocument();
  });

  it('hides "Recomeçar daqui" when the page does not allow a restart', () => {
    renderWithProviders(<MessageBubble message={makeIdeaMessage({ author: 'agent', kind: 'text' })} />);
    expect(restartButton()).not.toBeInTheDocument();
  });
});

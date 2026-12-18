import { screen } from '@testing-library/react';
import { AxiosError, AxiosHeaders } from 'axios';
import { describe, expect, it, vi } from 'vitest';
import { queryKeys } from '../../hooks/useWebSocket';
import { api } from '../../services/api';
import { renderWithProviders, setupUser } from '../../test/utils';
import { makeIdea, makeIdeaMessage } from '../../test/factories';
import { RestartDialog, revertedText } from './RestartDialog';

let user: ReturnType<typeof setupUser>;

beforeEach(() => {
  user = setupUser();
});

const NOTHING_REVERTED = { rounds_reverted: [], decisions_reverted: [] };

function apiError(status: number, body: object): AxiosError {
  const headers = new AxiosHeaders();
  return new AxiosError('Request failed', 'ERR_BAD_REQUEST', undefined, undefined, {
    status,
    statusText: '',
    data: body,
    headers,
    config: { headers },
  });
}

const confirmButton = () => screen.getByRole('button', { name: /^recomeçar$/i });

describe('RestartDialog', () => {
  it('shows the exact number of messages from the preview', async () => {
    const preview = vi
      .spyOn(api, 'restartPreview')
      .mockResolvedValue({ message_id: 'a1', messages_count: 1, draft_discarded: false, reopens_product: false, ...NOTHING_REVERTED });
    renderWithProviders(<RestartDialog ideaId="i1" messageId="a1" onClose={() => {}} />);
    expect(await screen.findByText('1 mensagem será arquivada.')).toBeInTheDocument();
    expect(preview).toHaveBeenCalledWith('i1', 'a1');
    expect(screen.queryByTestId('restart-draft-warning')).not.toBeInTheDocument();
    expect(screen.queryByTestId('restart-reopens-warning')).not.toBeInTheDocument();
    expect(screen.queryByTestId('restart-reverts-warning')).not.toBeInTheDocument();
    expect(confirmButton()).toBeEnabled();
  });

  it('warns that the PRD draft is discarded when the preview says so', async () => {
    vi.spyOn(api, 'restartPreview').mockResolvedValue({ message_id: 'a1', messages_count: 4, draft_discarded: true, reopens_product: false, ...NOTHING_REVERTED });
    renderWithProviders(<RestartDialog ideaId="i1" messageId="a1" onClose={() => {}} />);
    expect(await screen.findByText('4 mensagens serão arquivadas.')).toBeInTheDocument();
    expect(screen.getByTestId('restart-draft-warning')).toHaveTextContent(/rascunho do PRD/i);
  });

  it('warns that the epic product goes back to review when the preview says so', async () => {
    vi.spyOn(api, 'restartPreview').mockResolvedValue({
      message_id: 'a1',
      messages_count: 2,
      draft_discarded: true,
      reopens_product: true,
      ...NOTHING_REVERTED,
    });
    renderWithProviders(<RestartDialog ideaId="i1" messageId="a1" onClose={() => {}} />);
    expect(await screen.findByTestId('restart-reopens-warning')).toHaveTextContent(/produto em revisão/i);
  });

  it('lists the rounds and decisions a technical restart reverts', async () => {
    vi.spyOn(api, 'restartPreview').mockResolvedValue({
      message_id: 'a1',
      messages_count: 3,
      draft_discarded: false,
      reopens_product: false,
      rounds_reverted: [1, 2],
      decisions_reverted: ['D1', 'D2', 'D4'],
    });
    renderWithProviders(<RestartDialog ideaId="i1" messageId="a1" onClose={() => {}} />);
    const warning = await screen.findByTestId('restart-reverts-warning');
    expect(warning).toHaveTextContent('As rodadas 1, 2 são revertidas e 3 decisões voltam ao estado anterior (D1, D2, D4).');
    expect(warning).toHaveTextContent(/aprovação técnica é retirada/i);
  });

  it('names a single reverted round and decision', () => {
    expect(revertedText([2], ['D3'])).toBe('A rodada 2 é revertida e a decisão D3 volta ao estado anterior.');
    expect(revertedText([3], [])).toBe('A rodada 3 é revertida e nenhuma decisão muda.');
  });

  it('shows a preview error as the server sends it and cannot confirm', async () => {
    vi.spyOn(api, 'restartPreview').mockRejectedValue(
      apiError(422, { detail: 'Só é possível recomeçar a partir de uma resposta do agente', code: 'message_not_restartable' }),
    );
    renderWithProviders(<RestartDialog ideaId="i1" messageId="a1" onClose={() => {}} />);
    expect(await screen.findByRole('alert')).toHaveTextContent('Só é possível recomeçar a partir de uma resposta do agente');
    expect(confirmButton()).toBeDisabled();
  });

  it('restarts, refreshes the idea and closes', async () => {
    vi.spyOn(api, 'restartPreview').mockResolvedValue({ message_id: 'a1', messages_count: 1, draft_discarded: false, reopens_product: false, ...NOTHING_REVERTED });
    const restarted = makeIdea({ messages: [makeIdeaMessage({ id: 'u1' })] });
    const restart = vi.spyOn(api, 'restartIdea').mockResolvedValue(restarted);
    const onClose = vi.fn();
    const { client } = renderWithProviders(<RestartDialog ideaId="i1" messageId="a1" onClose={onClose} />);
    const invalidate = vi.spyOn(client, 'invalidateQueries');
    await screen.findByText('1 mensagem será arquivada.');
    await user.click(confirmButton());
    expect(restart).toHaveBeenCalledWith('i1', 'a1');
    expect(onClose).toHaveBeenCalled();
    expect(client.getQueryData(queryKeys.idea('i1'))).toEqual(restarted);
    expect(invalidate).toHaveBeenCalledWith({ queryKey: queryKeys.idea('i1') });
  });

  it('shows "no runner online" from the server and stays open', async () => {
    vi.spyOn(api, 'restartPreview').mockResolvedValue({ message_id: 'a1', messages_count: 1, draft_discarded: false, reopens_product: false, ...NOTHING_REVERTED });
    vi.spyOn(api, 'restartIdea').mockRejectedValue(
      apiError(409, { detail: 'Nenhum Local Runner online para este projeto', code: 'runner_offline' }),
    );
    const onClose = vi.fn();
    renderWithProviders(<RestartDialog ideaId="i1" messageId="a1" onClose={onClose} />);
    await screen.findByText('1 mensagem será arquivada.');
    await user.click(confirmButton());
    expect(await screen.findByRole('alert')).toHaveTextContent('Nenhum Local Runner online para este projeto');
    expect(onClose).not.toHaveBeenCalled();
  });

  it('cancels without restarting', async () => {
    vi.spyOn(api, 'restartPreview').mockResolvedValue({ message_id: 'a1', messages_count: 1, draft_discarded: false, reopens_product: false, ...NOTHING_REVERTED });
    const restart = vi.spyOn(api, 'restartIdea');
    const onClose = vi.fn();
    renderWithProviders(<RestartDialog ideaId="i1" messageId="a1" onClose={onClose} />);
    await user.click(screen.getByRole('button', { name: 'Cancelar' }));
    expect(onClose).toHaveBeenCalled();
    expect(restart).not.toHaveBeenCalled();
  });

  it('calls onStart immediately when confirming the restart before the request settles', async () => {
    vi.spyOn(api, 'restartPreview').mockResolvedValue({ message_id: 'a1', messages_count: 1, draft_discarded: false, reopens_product: false, ...NOTHING_REVERTED });
    let resolveRestart!: (idea: ReturnType<typeof makeIdea>) => void;
    vi.spyOn(api, 'restartIdea').mockImplementation(
      () =>
        new Promise((resolve) => {
          resolveRestart = resolve;
        }),
    );
    const onStart = vi.fn();
    const onClose = vi.fn();
    renderWithProviders(<RestartDialog ideaId="i1" messageId="a1" onStart={onStart} onClose={onClose} />);
    await screen.findByText('1 mensagem será arquivada.');
    await user.click(confirmButton());
    expect(onStart).toHaveBeenCalledTimes(1);
    expect(onClose).not.toHaveBeenCalled();
    resolveRestart(makeIdea());
  });
});

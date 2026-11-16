import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { queryKeys } from '../../hooks/useWebSocket';
import { api } from '../../services/api';
import {
  makeEpic,
  makeIdea,
  makeIdeaMessage,
  makeBoard,
  makeIdeaTurn,
  makeProject,
  renderWithProviders,
  withProject,
} from '../../test/utils';
import type { Epic, TechDecision, TechRound } from '../../types/api';
import { TechnicalTab } from './TechnicalTab';

afterEach(() => {
  vi.restoreAllMocks();
  window.localStorage.clear();
});

const online = makeProject({ runner_online: true });

const render = (epic: Epic, project = online) => renderWithProviders(withProject(<TechnicalTab epic={epic} />, project));

const round: TechRound = {
  id: 'r1',
  kind: 'initial',
  seq: 1,
  scope: [],
  changed_outside_scope: [],
  started_at: '2026-11-01T10:00:00Z',
  closed_at: null,
};

const decision: TechDecision = {
  key: 'D1',
  position: 0,
  review_state: 'approved',
  review_comment: null,
  changed_in_round_seq: null,
  current: {
    version: 1,
    round_id: 'r1',
    title: 'OAuth do GitHub',
    description: 'Login via OAuth.',
    requirement_refs: ['RF-01'],
    cross_cutting: false,
    tradeoffs: 't',
    impacts: 'i',
    adr: null,
    created_at: '2026-11-01T10:00:00Z',
  },
  previous: null,
  versions_count: 1,
};

const conversation = makeIdea({
  id: 'tc1',
  title: 'Auth',
  messages: [makeIdeaMessage({ id: 'm1', author: 'system', body: 'Refinamento técnico do épico «Auth».' })],
});

describe('TechnicalTab (feature 029)', () => {
  it('starts the refinement from the empty state', async () => {
    const start = vi
      .spyOn(api, 'startTechnical')
      .mockResolvedValue(makeEpic({ technical_conversation_id: 'tc1', open_round: round }));
    const { client } = render(makeEpic());
    await userEvent.click(screen.getByRole('button', { name: 'Iniciar refinamento técnico' }));
    expect(start).toHaveBeenCalledWith('p1', 'e1');
    // The page re-renders from the cached epic (useEpic).
    await waitFor(() =>
      expect(client.getQueryData<Epic>(queryKeys.epic('p1', 'e1'))?.technical_conversation_id).toBe('tc1'),
    );
  });

  it('cannot start without a runner and shows the legacy technical text', () => {
    render(makeEpic({ technical_summary: 'Spike feito' }), makeProject({ runner_online: false }));
    expect(screen.getByRole('button', { name: 'Iniciar refinamento técnico' })).toBeDisabled();
    expect(screen.getByText(/Runner offline/)).toBeInTheDocument();
    expect(screen.getByText('Texto técnico anterior')).toBeInTheDocument();
    expect(screen.getByText('Spike feito')).toBeInTheDocument();
  });

  it('only starts while planning', () => {
    render(makeEpic({ status: 'executing' }));
    expect(screen.queryByRole('button', { name: 'Iniciar refinamento técnico' })).not.toBeInTheDocument();
  });

  it('chats in the open round and closes it', async () => {
    vi.spyOn(api, 'getIdea').mockResolvedValue(conversation);
    const send = vi.spyOn(api, 'sendIdeaMessage').mockResolvedValue({
      ...conversation,
      active_turn: makeIdeaTurn({ id: 't2' }),
    });
    const close = vi.spyOn(api, 'closeTechnical').mockResolvedValue(makeEpic({ technical_conversation_id: 'tc1', open_round: round }));
    render(makeEpic({ technical_conversation_id: 'tc1', open_round: round }));

    await screen.findByText('Refinamento técnico do épico «Auth».');
    await userEvent.type(screen.getByRole('textbox'), 'Use OAuth{Enter}');
    expect(send).toHaveBeenCalledWith('tc1', 'Use OAuth');
    // A turn is running: closing waits for it.
    await waitFor(() => expect(screen.getByRole('button', { name: 'Fechar refinamento' })).toBeDisabled());
    expect(close).not.toHaveBeenCalled();
  });

  it('closes the round when the agent is idle', async () => {
    vi.spyOn(api, 'getIdea').mockResolvedValue(conversation);
    const close = vi.spyOn(api, 'closeTechnical').mockResolvedValue(makeEpic({ technical_conversation_id: 'tc1', open_round: round }));
    render(makeEpic({ technical_conversation_id: 'tc1', open_round: round }));
    await screen.findByText('Refinamento técnico do épico «Auth».');
    await userEvent.click(screen.getByRole('button', { name: 'Fechar refinamento' }));
    expect(close).toHaveBeenCalledWith('p1', 'e1');
  });

  it('retries the failed turn of the system message that opened the round', async () => {
    vi.spyOn(api, 'getIdea').mockResolvedValue({
      ...conversation,
      retry_turn_id: 't1',
      messages: [
        ...conversation.messages,
        makeIdeaMessage({ id: 'e1', seq: 2, author: 'system', kind: 'error', turn_id: 't1', body: 'boom' }),
      ],
    });
    const retryTurn = vi
      .spyOn(api, 'retryIdeaTurn')
      .mockResolvedValue({ ...conversation, active_turn: makeIdeaTurn({ id: 't2' }) });
    render(makeEpic({ technical_conversation_id: 'tc1', open_round: round }));
    await userEvent.click(await screen.findByRole('button', { name: /tentar novamente/i }));
    expect(retryTurn).toHaveBeenCalledWith('tc1', 't1');
  });

  it('shows the technical close status in the conversation', async () => {
    vi.spyOn(api, 'getIdea').mockResolvedValue({
      ...conversation,
      messages: [
        ...conversation.messages,
        makeIdeaMessage({ id: 'm2', seq: 2, author: 'system', kind: 'prd_status', payload: { status: 'generating' } }),
      ],
      active_turn: makeIdeaTurn({ kind: 'tech_close' }),
    });
    render(makeEpic({ technical_conversation_id: 'tc1', open_round: round }));
    expect(await screen.findByText('Gerando decisões técnicas…')).toBeInTheDocument();
    expect(screen.getByRole('status', { name: 'Gerando decisões…' })).toBeInTheDocument();
  });

  it('shows the summary and decisions after the round, with the conversation on demand', async () => {
    const getIdea = vi.spyOn(api, 'getIdea').mockResolvedValue(conversation);
    render(
      makeEpic({
        technical_conversation_id: 'tc1',
        technical_summary: '## Arquitetura\n\nReaproveita o Discover.',
        technical_revision: 1,
        decisions: [decision],
      }),
    );
    expect(screen.getByText('Reaproveita o Discover.')).toBeInTheDocument();
    expect(screen.getByRole('listitem', { name: 'Decisão D1' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Fechar refinamento' })).not.toBeInTheDocument();
    expect(getIdea).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole('button', { name: 'Ver conversa' }));
    expect(await screen.findByText('Refinamento técnico do épico «Auth».')).toBeInTheDocument();
    expect(screen.queryByRole('textbox')).not.toBeInTheDocument();
  });
});

describe('TechnicalTab approval (feature 029, US3)', () => {
  const second: TechDecision = { ...decision, key: 'D2', position: 1, current: { ...decision.current, title: 'Sessões' } };
  const refined = makeEpic({
    technical_conversation_id: 'tc1',
    technical_summary: 'Resumo',
    technical_revision: 1,
    decisions: [decision, second],
  });

  it('sends the decisions marked Revisar with their comments', async () => {
    const review = vi.spyOn(api, 'reviewTechnical').mockResolvedValue(refined);
    render(refined);
    expect(screen.getByRole('button', { name: 'Aprovar épico' })).toBeInTheDocument();
    const row = screen.getByRole('listitem', { name: 'Decisão D2' });
    await userEvent.click(within(row).getByRole('radio', { name: 'Revisar' }));
    await userEvent.type(within(row).getByLabelText('O que te incomoda? (opcional)'), 'Use JWT');
    await userEvent.click(screen.getByRole('button', { name: 'Enviar 1 para revisão' }));
    expect(review).toHaveBeenCalledWith('p1', 'e1', 1, [{ key: 'D2', comment: 'Use JWT' }]);
    // Sent: the draft is discarded and every decision is Aprovado again.
    await waitFor(() => expect(screen.getByRole('button', { name: 'Aprovar épico' })).toBeInTheDocument());
  });

  it('approves the epic choosing the board', async () => {
    vi.spyOn(api, 'listBoards').mockResolvedValue([makeBoard()]);
    const approve = vi.spyOn(api, 'approveEpic').mockResolvedValue(makeEpic({ ...refined, status: 'preparing' }));
    render(refined);
    await userEvent.click(screen.getByRole('button', { name: 'Aprovar épico' }));
    const dialog = await screen.findByRole('dialog');
    await waitFor(() => expect(within(dialog).getByLabelText('Quadro dos cards')).toHaveValue('b1'));
    await userEvent.click(within(dialog).getByRole('button', { name: /Aprovar épico/ }));
    expect(approve).toHaveBeenCalledWith('p1', 'e1', 1, 'b1');
  });

  it('keeps the decisions read-only while a review round is open, showing its scope', async () => {
    vi.spyOn(api, 'getIdea').mockResolvedValue({
      ...conversation,
      messages: [
        ...conversation.messages,
        makeIdeaMessage({
          id: 'm2',
          seq: 2,
          author: 'system',
          kind: 'review_scope',
          body: 'Rodada de revisão: D2',
          payload: { items: [{ key: 'D2', comment: 'Use JWT' }], round_seq: 2 },
        }),
      ],
    });
    render(
      makeEpic({
        ...refined,
        open_round: { ...round, id: 'r2', kind: 'review', seq: 2, scope: [{ key: 'D2', comment: 'Use JWT' }] },
        decisions: [decision, { ...second, review_state: 'review', review_comment: 'Use JWT' }],
      }),
    );
    expect(await screen.findByText('Rodada de revisão: D2')).toBeInTheDocument();
    expect(screen.getByText('D2: Use JWT')).toBeInTheDocument();
    expect(screen.getByText('em revisão')).toBeInTheDocument();
    expect(screen.queryByRole('radio')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Aprovar épico' })).not.toBeInTheDocument();
  });
});

describe('TechnicalTab with the product in review (recomeçar conversas, D6)', () => {
  const renderInReview = (epic: Epic) =>
    renderWithProviders(withProject(<TechnicalTab epic={{ ...epic, product_in_review: true, source_idea_id: 'i1' }} />, online), {
      route: '/',
    });

  it('cannot start the refinement and says why, with the way back to the product', () => {
    renderInReview(makeEpic());
    expect(screen.getByRole('button', { name: 'Iniciar refinamento técnico' })).toBeDisabled();
    const notice = screen.getByTestId('product-review-notice');
    expect(within(notice).getByRole('link', { name: /voltar à conversa de produto/i })).toHaveAttribute(
      'href',
      '/projects/p1/discover/i1',
    );
  });

  it('blocks the open round: no closing and no messages', async () => {
    vi.spyOn(api, 'getIdea').mockResolvedValue(conversation);
    renderInReview(makeEpic({ technical_conversation_id: 'tc1', open_round: round }));
    await screen.findByText('Refinamento técnico do épico «Auth».');
    expect(screen.getByRole('button', { name: 'Fechar refinamento' })).toBeDisabled();
    expect(screen.getByRole('textbox')).toBeDisabled();
    expect(screen.getByTestId('chat-input-blocked')).toHaveTextContent(/produto em revisão/i);
  });

  it('disables the approval of a refined epic', async () => {
    vi.spyOn(api, 'getIdea').mockResolvedValue(conversation);
    renderInReview(
      makeEpic({ technical_conversation_id: 'tc1', technical_revision: 1, technical_summary: '## Arq', decisions: [decision] }),
    );
    expect(screen.getByRole('button', { name: 'Aprovar épico' })).toBeDisabled();
  });
});

describe('TechnicalTab restart (recomeçar conversas, D9)', () => {
  const replied = {
    ...conversation,
    messages: [...conversation.messages, makeIdeaMessage({ id: 'a1', seq: 2, author: 'agent', body: 'Use OAuth.' })],
  };
  const refined = makeEpic({ technical_conversation_id: 'tc1', technical_revision: 1, technical_summary: '## Arq', decisions: [decision] });

  it('restarts a closed round from an agent reply, showing what it reverts', async () => {
    vi.spyOn(api, 'getIdea').mockResolvedValue(replied);
    const preview = vi.spyOn(api, 'restartPreview').mockResolvedValue({
      message_id: 'a1',
      messages_count: 2,
      draft_discarded: false,
      reopens_product: false,
      rounds_reverted: [1],
      decisions_reverted: ['D1'],
    });
    const restart = vi
      .spyOn(api, 'restartIdea')
      .mockResolvedValue({ ...conversation, epic_id: 'e1', project_id: 'p1', active_turn: makeIdeaTurn({ id: 't2' }) });
    const { client } = render(refined);
    const invalidate = vi.spyOn(client, 'invalidateQueries');
    await userEvent.click(screen.getByRole('button', { name: 'Ver conversa' }));
    await userEvent.click(await screen.findByTestId('restart-from'));
    expect(preview).toHaveBeenCalledWith('tc1', 'a1');
    expect(await screen.findByTestId('restart-reverts-warning')).toHaveTextContent(
      'A rodada 1 é revertida e a decisão D1 volta ao estado anterior.',
    );
    await userEvent.click(screen.getByRole('button', { name: /^recomeçar$/i }));
    expect(restart).toHaveBeenCalledWith('tc1', 'a1');
    // The reverted epic is fetched again.
    expect(invalidate).toHaveBeenCalledWith({ queryKey: queryKeys.epic('p1', 'e1') });
  });

  it('offers the restart in the open round, but not while the agent answers', async () => {
    vi.spyOn(api, 'getIdea').mockResolvedValue(replied);
    render(makeEpic({ technical_conversation_id: 'tc1', open_round: round }));
    expect(await screen.findByTestId('restart-from')).toBeInTheDocument();
    vi.spyOn(api, 'getIdea').mockResolvedValue({ ...replied, active_turn: makeIdeaTurn({ id: 't2' }) });
    render(makeEpic({ id: 'e2', technical_conversation_id: 'tc2', open_round: round }));
    await waitFor(() => expect(screen.getAllByText('Use OAuth.')).toHaveLength(2));
    expect(screen.getAllByTestId('restart-from')).toHaveLength(1);
  });

  it('does not offer the restart outside planning (RF-13)', async () => {
    vi.spyOn(api, 'getIdea').mockResolvedValue(replied);
    render({ ...refined, status: 'executing' });
    await userEvent.click(screen.getByRole('button', { name: 'Ver conversa' }));
    expect(await screen.findByText('Use OAuth.')).toBeInTheDocument();
    expect(screen.queryByTestId('restart-from')).not.toBeInTheDocument();
  });

  it('does not offer the restart with the product in review (RF-13)', async () => {
    vi.spyOn(api, 'getIdea').mockResolvedValue(replied);
    const epic = makeEpic({ technical_conversation_id: 'tc1', open_round: round, product_in_review: true, source_idea_id: 'i1' });
    renderWithProviders(withProject(<TechnicalTab epic={epic} />, online), { route: '/' });
    expect(await screen.findByText('Use OAuth.')).toBeInTheDocument();
    expect(screen.queryByTestId('restart-from')).not.toBeInTheDocument();
  });
});

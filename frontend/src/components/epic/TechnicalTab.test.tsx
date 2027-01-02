import { screen, waitFor, within } from '@testing-library/react';
import { AxiosError, AxiosHeaders } from 'axios';
import { useState } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { queryKeys } from '../../hooks/useWebSocket';
import { api } from '../../services/api';
import { draftKey, writeDraft } from '../../services/preferences';
import {
  makeBoard,
  makeCard,
  makeEpic,
  makeEpicRepository,
  makeEpicSummary,
  makeIdea,
  makeIdeaMessage,
  makeIdeaTurn,
  makeProject,
  makeTechRound,
} from '../../test/factories';
import { renderWithProviders, setupUser, withProject } from '../../test/utils';
import type { Epic, Idea, TechDecision, TechRound } from '../../types/api';
import { TechnicalTab } from './TechnicalTab';

let user: ReturnType<typeof setupUser>;

beforeEach(() => {
  user = setupUser();
  vi.spyOn(api, 'getIdeaTurnFallbacks').mockResolvedValue([]);
});

afterEach(() => {
  vi.restoreAllMocks();
  window.localStorage.clear();
});

const project = makeProject();

const render = (epic: Epic) => renderWithProviders(withProject(<TechnicalTab epic={epic} />, project));

const round: TechRound = makeTechRound();

const decision: TechDecision = {
  key: 'D1',
  position: 0,
  review_state: 'approved',
  review_comment: null,
  changed_in_round_seq: null,
  pending: false,
  current: {
    version: 1,
    round_id: 'r1',
    title: 'OAuth do GitHub',
    description: 'Login via OAuth.',
    requirement_refs: ['RF-01'],
    repositories: [{ id: 'repo-1', label: 'api', unlinked: false }],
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
    await user.click(screen.getByRole('button', { name: 'Iniciar refinamento técnico' }));
    expect(start).toHaveBeenCalledWith('p1', 'e1');
    // The page re-renders from the cached epic (useEpic).
    await waitFor(() =>
      expect(client.getQueryData<Epic>(queryKeys.epic('p1', 'e1'))?.technical_conversation_id).toBe('tc1'),
    );
  });

  it('shows the legacy technical text in the empty state', () => {
    render(makeEpic({ technical_summary: 'Spike feito' }));
    expect(screen.getByRole('button', { name: 'Iniciar refinamento técnico' })).toBeEnabled();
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
    await user.type(screen.getByRole('textbox'), 'Use OAuth{Enter}');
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
    await user.click(screen.getByRole('button', { name: 'Fechar refinamento' }));
    expect(close).toHaveBeenCalledWith('p1', 'e1');
  });

  it('warns that a complement round closed with nothing new and keeps the round open', async () => {
    const emptied = makeIdea({
      id: 'tc1',
      title: 'Auth',
      messages: [
        makeIdeaMessage({ id: 'm1', author: 'system', body: 'Rodada complementar.' }),
        makeIdeaMessage({
          id: 'm2',
          author: 'system',
          kind: 'prd_status',
          body: 'Nenhuma decisão nova foi adicionada; continue a conversa ou cancele a rodada',
          payload: { status: 'empty' },
        }),
      ],
    });
    vi.spyOn(api, 'getIdea').mockResolvedValue(emptied);
    render(makeEpic({ technical_conversation_id: 'tc1', open_round: makeTechRound({ kind: 'complement' }) }));
    const line = await screen.findByTestId('message-prd-status');
    expect(line).toHaveAttribute('data-prd-status', 'empty');
    expect(line).toHaveTextContent('Nenhuma decisão nova foi adicionada; continue a conversa ou cancele a rodada');
    expect(screen.getByRole('button', { name: 'Fechar refinamento' })).toBeEnabled();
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
    await user.click(await screen.findByRole('button', { name: /tentar novamente/i }));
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
    await user.click(screen.getByRole('button', { name: 'Ver conversa' }));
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
    repositories: [makeEpicRepository()],
  });

  it('sends the decisions marked Revisar with their comments', async () => {
    const review = vi.spyOn(api, 'reviewTechnical').mockResolvedValue(refined);
    render(refined);
    expect(screen.getByRole('button', { name: 'Aprovar épico' })).toBeInTheDocument();
    const row = screen.getByRole('listitem', { name: 'Decisão D2' });
    await user.click(within(row).getByRole('radio', { name: 'Revisar' }));
    await user.type(within(row).getByLabelText('O que te incomoda? (opcional)'), 'Use JWT');
    await user.click(screen.getByRole('button', { name: 'Enviar 1 para revisão' }));
    expect(review).toHaveBeenCalledWith('p1', 'e1', 1, [{ key: 'D2', comment: 'Use JWT' }]);
    // Sent: the draft is discarded and every decision is Aprovado again.
    await waitFor(() => expect(screen.getByRole('button', { name: 'Aprovar épico' })).toBeInTheDocument());
  });

  it('approves the epic choosing the board', async () => {
    vi.spyOn(api, 'listBoards').mockResolvedValue([makeBoard()]);
    const approve = vi.spyOn(api, 'approveEpic').mockResolvedValue(makeEpic({ ...refined, status: 'preparing' }));
    render(refined);
    await user.click(screen.getByRole('button', { name: 'Aprovar épico' }));
    const dialog = await screen.findByRole('dialog');
    await waitFor(() => expect(within(dialog).getByLabelText('Quadro dos cards')).toHaveValue('b1'));
    await user.click(within(dialog).getByRole('button', { name: /Aprovar épico/ }));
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
    renderWithProviders(withProject(<TechnicalTab epic={{ ...epic, product_in_review: true, source_idea_id: 'i1' }} />, makeProject()), {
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
    await user.click(screen.getByRole('button', { name: 'Ver conversa' }));
    await user.click(await screen.findByTestId('restart-from'));
    expect(preview).toHaveBeenCalledWith('tc1', 'a1');
    expect(await screen.findByTestId('restart-reverts-warning')).toHaveTextContent(
      'A rodada 1 é revertida e a decisão D1 volta ao estado anterior.',
    );
    await user.click(screen.getByRole('button', { name: /^recomeçar$/i }));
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
    await user.click(screen.getByRole('button', { name: 'Ver conversa' }));
    expect(await screen.findByText('Use OAuth.')).toBeInTheDocument();
    expect(screen.queryByTestId('restart-from')).not.toBeInTheDocument();
  });

  it('does not offer the restart with the product in review (RF-13)', async () => {
    vi.spyOn(api, 'getIdea').mockResolvedValue(replied);
    const epic = makeEpic({ technical_conversation_id: 'tc1', open_round: round, product_in_review: true, source_idea_id: 'i1' });
    renderWithProviders(withProject(<TechnicalTab epic={epic} />, makeProject()), { route: '/' });
    expect(await screen.findByText('Use OAuth.')).toBeInTheDocument();
    expect(screen.queryByTestId('restart-from')).not.toBeInTheDocument();
  });
});

describe('TechnicalTab complement round (AD-506)', () => {
  const refined = makeEpic({
    technical_conversation_id: 'tc1',
    technical_summary: 'Resumo',
    technical_revision: 1,
    decisions: [decision],
    repositories: [makeEpicRepository()],
  });
  const OPEN = 'Nova rodada complementar';

  function failure(status: number, code: string) {
    const config = { headers: new AxiosHeaders() };
    return new AxiosError(String(status), 'ERR_BAD_REQUEST', config, null, {
      status,
      statusText: 'err',
      headers: {},
      config,
      data: { detail: 'recusado', code },
    });
  }

  it('invalidates queryKeys.idea when the complement round opens', async () => {
    vi.spyOn(api, 'complementTechnical').mockResolvedValue(
      makeEpic({ ...refined, open_round: { ...round, id: 'r2', kind: 'complement', seq: 2, objective: 'Cobrir' } }),
    );
    const { client } = render(refined);
    const invalidate = vi.spyOn(client, 'invalidateQueries');
    await user.click(screen.getByRole('button', { name: OPEN }));
    await user.type(screen.getByLabelText('Objetivo da rodada'), 'Cobrir');
    await user.click(screen.getByRole('button', { name: 'Abrir rodada' }));
    await waitFor(() => expect(invalidate).toHaveBeenCalledWith({ queryKey: queryKeys.idea('tc1') }));
  });

  it('opens the round with the trimmed objective, which only enables when filled', async () => {
    const opened = makeEpic({
      ...refined,
      open_round: { ...round, id: 'r2', kind: 'complement', seq: 2, objective: 'Cobrir relatórios' },
    });
    const complement = vi.spyOn(api, 'complementTechnical').mockResolvedValue(opened);
    const { client } = render(refined);
    await user.click(screen.getByRole('button', { name: OPEN }));
    const confirm = screen.getByRole('button', { name: 'Abrir rodada' });
    expect(confirm).toBeDisabled();
    await user.type(screen.getByLabelText('Objetivo da rodada'), '   ');
    expect(confirm).toBeDisabled();
    expect(screen.getByText('Informe o objetivo da rodada (1 a 2000 caracteres).')).toBeInTheDocument();
    await user.type(screen.getByLabelText('Objetivo da rodada'), ' Cobrir relatórios ');
    await user.click(confirm);
    expect(complement).toHaveBeenCalledWith('p1', 'e1', 'Cobrir relatórios');
    await waitFor(() => expect(client.getQueryData<Epic>(queryKeys.epic('p1', 'e1'))?.open_round?.kind).toBe('complement'));
  });

  it('explains a refused objective and keeps the dialog open', async () => {
    vi.spyOn(api, 'complementTechnical').mockRejectedValue(failure(422, 'validation_error'));
    render(refined);
    await user.click(screen.getByRole('button', { name: OPEN }));
    await user.type(screen.getByLabelText('Objetivo da rodada'), 'Algo');
    await user.click(screen.getByRole('button', { name: 'Abrir rodada' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Informe o objetivo da rodada, com até 2000 caracteres.');
    expect(screen.getByLabelText('Objetivo da rodada')).toBeInTheDocument();
  });

  it('shows a conflict in the dialog', async () => {
    vi.spyOn(api, 'complementTechnical').mockRejectedValue(failure(409, 'round_open'));
    render(refined);
    await user.click(screen.getByRole('button', { name: OPEN }));
    await user.type(screen.getByLabelText('Objetivo da rodada'), 'Algo');
    await user.click(screen.getByRole('button', { name: 'Abrir rodada' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Já existe uma rodada do refinamento técnico aberta.');
  });

  it.each([
    ['archived', makeEpic({ ...refined, archived_at: '2026-11-01T10:00:00Z', archived_by: 'admin', archive_reason: 'x' })],
    ['completed', makeEpic({ ...refined, status: 'completed' })],
    ['without decisions', makeEpic({ ...refined, decisions: [] })],
  ])('does not offer the button: %s', (_name, epic) => {
    render(epic);
    expect(screen.queryByRole('button', { name: OPEN })).not.toBeInTheDocument();
  });

  it('disables the button while the product is in review', () => {
    render(makeEpic({ ...refined, product_in_review: true }));
    expect(screen.getByRole('button', { name: OPEN })).toBeDisabled();
  });

  it('shows the open complement round with its title and objective', async () => {
    vi.spyOn(api, 'getIdea').mockResolvedValue(conversation);
    render(
      makeEpic({
        ...refined,
        open_round: { ...round, id: 'r2', kind: 'complement', seq: 2, objective: 'Cobrir relatórios' },
      }),
    );
    expect(await screen.findByRole('heading', { name: 'Rodada complementar' })).toBeInTheDocument();
    expect(screen.getByText('Cobrir relatórios')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: OPEN })).not.toBeInTheDocument();
  });
});

describe('TechnicalTab cancel complement round (AD-508)', () => {
  const complementRound: TechRound = { ...round, id: 'r2', kind: 'complement', seq: 2, objective: 'Cobrir relatórios' };
  const refined = makeEpic({
    technical_conversation_id: 'tc1',
    technical_summary: 'Resumo',
    technical_revision: 1,
    decisions: [decision],
    repositories: [makeEpicRepository()],
  });
  const CANCEL = 'Cancelar rodada';

  it('asks for confirmation before cancelling and only calls the API on confirm', async () => {
    vi.spyOn(api, 'getIdea').mockResolvedValue(conversation);
    const cancel = vi.spyOn(api, 'cancelComplement').mockResolvedValue(refined);
    const { client } = render(makeEpic({ ...refined, open_round: complementRound }));
    const invalidate = vi.spyOn(client, 'invalidateQueries');
    await user.click(await screen.findByRole('button', { name: CANCEL }));
    expect(cancel).not.toHaveBeenCalled();
    const dialog = screen.getByRole('dialog');
    await user.click(within(dialog).getByRole('button', { name: CANCEL }));
    expect(cancel).toHaveBeenCalledWith('p1', 'e1');
    await waitFor(() => expect(client.getQueryData<Epic>(queryKeys.epic('p1', 'e1'))?.open_round).toBeNull());
    expect(invalidate).toHaveBeenCalledWith({ queryKey: queryKeys.idea('tc1') });
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
  });

  it('dismissing the dialog does not cancel the round', async () => {
    vi.spyOn(api, 'getIdea').mockResolvedValue(conversation);
    const cancel = vi.spyOn(api, 'cancelComplement').mockResolvedValue(refined);
    render(makeEpic({ ...refined, open_round: complementRound }));
    await user.click(await screen.findByRole('button', { name: CANCEL }));
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Cancelar' }));
    expect(cancel).not.toHaveBeenCalled();
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });

  it('shows a refusal in the dialog and keeps it open', async () => {
    vi.spyOn(api, 'getIdea').mockResolvedValue(conversation);
    const config = { headers: new AxiosHeaders() };
    vi.spyOn(api, 'cancelComplement').mockRejectedValue(
      new AxiosError('409', 'ERR_BAD_REQUEST', config, null, {
        status: 409,
        statusText: 'Conflict',
        headers: {},
        config,
        data: { detail: 'recusado', code: 'round_not_open' },
      }),
    );
    render(makeEpic({ ...refined, open_round: complementRound }));
    await user.click(await screen.findByRole('button', { name: CANCEL }));
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: CANCEL }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Nenhuma rodada do refinamento técnico está aberta.');
    expect(screen.getByRole('dialog')).toBeInTheDocument();
  });

  it.each([
    ['review', { ...round, id: 'r3', kind: 'review' as const, seq: 2 }],
    ['initial', round],
  ])('does not offer the button on a %s round', async (_name, open) => {
    vi.spyOn(api, 'getIdea').mockResolvedValue(conversation);
    render(makeEpic({ ...refined, open_round: open }));
    await screen.findByRole('button', { name: 'Fechar refinamento' });
    expect(screen.queryByRole('button', { name: CANCEL })).not.toBeInTheDocument();
  });

  it('disables the button while the product is in review', async () => {
    vi.spyOn(api, 'getIdea').mockResolvedValue(conversation);
    render(makeEpic({ ...refined, product_in_review: true, open_round: complementRound }));
    expect(await screen.findByRole('button', { name: CANCEL })).toBeDisabled();
  });
});

describe('TechnicalTab error coordination and TECH_CLOSE retry (D4, D5)', () => {
  const deferred = <T,>() => {
    let resolve!: (value: T) => void;
    let reject!: (reason?: unknown) => void;
    const promise = new Promise<T>((res, rej) => {
      resolve = res;
      reject = rej;
    });
    return { promise, resolve, reject };
  };

  function conflict(code: string) {
    const config = { headers: new AxiosHeaders() };
    return new AxiosError('409', 'ERR_BAD_REQUEST', config, null, {
      status: 409,
      statusText: 'Conflict',
      headers: {},
      config,
      data: { detail: 'conflito', code },
    });
  }

  const RUNNER_OFFLINE_TEXT = 'Runner offline: conecte um runner ao projeto para continuar.';
  const TURN_IN_PROGRESS_TEXT = 'O agente ainda está respondendo. Aguarde o fim do turno.';

  it('clears close error immediately when starting a chat action and shows a new error if it fails', async () => {
    vi.spyOn(api, 'getIdea').mockResolvedValue(conversation);
    vi.spyOn(api, 'closeTechnical').mockRejectedValueOnce(conflict('runner_offline'));
    const pendingSend = deferred<Idea>();
    vi.spyOn(api, 'sendIdeaMessage').mockReturnValueOnce(pendingSend.promise);

    render(makeEpic({ technical_conversation_id: 'tc1', open_round: round }));
    await screen.findByText('Refinamento técnico do épico «Auth».');

    await user.click(screen.getByRole('button', { name: 'Fechar refinamento' }));
    expect(await screen.findByText(RUNNER_OFFLINE_TEXT)).toBeInTheDocument();

    await user.type(screen.getByRole('textbox'), 'Nova mensagem{Enter}');
    await waitFor(() => expect(screen.queryByText(RUNNER_OFFLINE_TEXT)).not.toBeInTheDocument());

    pendingSend.reject(conflict('turn_in_progress'));
    expect(await screen.findByText(TURN_IN_PROGRESS_TEXT)).toBeInTheDocument();
  });

  it('clears chat lastError immediately when starting Fechar refinamento', async () => {
    vi.spyOn(api, 'getIdea').mockResolvedValue(conversation);
    vi.spyOn(api, 'sendIdeaMessage').mockRejectedValueOnce(conflict('runner_offline'));
    const pendingClose = deferred<Epic>();
    vi.spyOn(api, 'closeTechnical').mockReturnValueOnce(pendingClose.promise);

    render(makeEpic({ technical_conversation_id: 'tc1', open_round: round }));
    await screen.findByText('Refinamento técnico do épico «Auth».');

    await user.type(screen.getByRole('textbox'), 'oi{Enter}');
    expect(await screen.findByText(RUNNER_OFFLINE_TEXT)).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Fechar refinamento' }));
    await waitFor(() => expect(screen.queryByText(RUNNER_OFFLINE_TEXT)).not.toBeInTheDocument());
  });

  it('clears transient errors immediately on retry, retryTurn, answer, cancel and restart', async () => {
    // 1. close fails -> Reenviar (retry) clears close error immediately
    vi.spyOn(api, 'getIdea').mockResolvedValue({
      ...conversation,
      messages: [...conversation.messages, makeIdeaMessage({ id: 'u1', seq: 2, state: 'failed', body: 'segunda' })],
    });
    vi.spyOn(api, 'closeTechnical').mockRejectedValueOnce(conflict('runner_offline'));
    vi.spyOn(api, 'retryIdeaMessage').mockReturnValueOnce(deferred<Idea>().promise);

    const first = render(makeEpic({ technical_conversation_id: 'tc1', open_round: round }));
    await screen.findByText('falhou');
    await user.click(screen.getByRole('button', { name: 'Fechar refinamento' }));
    expect(await screen.findByText(RUNNER_OFFLINE_TEXT)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /reenviar/i }));
    await waitFor(() => expect(screen.queryByText(RUNNER_OFFLINE_TEXT)).not.toBeInTheDocument());
    first.unmount();

    // 2. close fails -> Tentar novamente (retryTurn) clears close error immediately
    vi.spyOn(api, 'getIdea').mockResolvedValue({
      ...conversation,
      retry_turn_id: 't2',
      messages: [
        ...conversation.messages,
        makeIdeaMessage({ id: 'e2', seq: 2, author: 'system', kind: 'error', turn_id: 't2', body: 'boom' }),
      ],
    });
    vi.spyOn(api, 'closeTechnical').mockRejectedValueOnce(conflict('runner_offline'));
    vi.spyOn(api, 'retryIdeaTurn').mockReturnValueOnce(deferred<Idea>().promise);

    const second = render(makeEpic({ technical_conversation_id: 'tc1', open_round: round }));
    await screen.findByText('boom');
    await user.click(screen.getByRole('button', { name: 'Fechar refinamento' }));
    expect(await screen.findByText(RUNNER_OFFLINE_TEXT)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /tentar novamente/i }));
    await waitFor(() => expect(screen.queryByText(RUNNER_OFFLINE_TEXT)).not.toBeInTheDocument());
    second.unmount();

    // 3. answer fails -> retrying answer clears lastError immediately
    vi.spyOn(api, 'getIdea').mockResolvedValue({
      ...conversation,
      messages: [
        ...conversation.messages,
        makeIdeaMessage({
          id: 'q1',
          seq: 2,
          author: 'agent',
          kind: 'questions',
          body: 'Pergunta:',
          payload: {
            answered: false,
            questions: [{ header: 'Banco', question: 'Qual banco?', options: [{ label: 'Postgres', description: 'SQL' }], multiSelect: false }],
          },
        }),
      ],
    });
    vi.spyOn(api, 'answerIdeaQuestions')
      .mockRejectedValueOnce(conflict('runner_offline'))
      .mockReturnValueOnce(deferred<Idea>().promise);

    const third = render(makeEpic({ technical_conversation_id: 'tc1', open_round: round }));
    await user.click(await screen.findByText('Postgres'));
    await user.click(screen.getByRole('button', { name: /enviar respostas/i }));
    expect(await screen.findByText(RUNNER_OFFLINE_TEXT)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /enviar respostas/i }));
    await waitFor(() => expect(screen.queryByText(RUNNER_OFFLINE_TEXT)).not.toBeInTheDocument());
    third.unmount();

    // 4. cancel fails -> retrying cancel clears lastError immediately
    vi.spyOn(api, 'getIdea').mockResolvedValue({
      ...conversation,
      active_turn: makeIdeaTurn({ id: 't3' }),
    });
    vi.spyOn(api, 'cancelIdeaTurn')
      .mockRejectedValueOnce(conflict('turn_not_running'))
      .mockReturnValueOnce(deferred<Idea>().promise);

    const fourth = render(makeEpic({ technical_conversation_id: 'tc1', open_round: round }));
    await user.click(await screen.findByRole('button', { name: /interromper/i }));
    expect(await screen.findByText('O turno já terminou.')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /interromper/i }));
    await waitFor(() => expect(screen.queryByText('O turno já terminou.')).not.toBeInTheDocument());
    fourth.unmount();

    // 5. close fails -> restart clears close error immediately on confirm
    vi.spyOn(api, 'getIdea').mockResolvedValue({
      ...conversation,
      messages: [...conversation.messages, makeIdeaMessage({ id: 'a1', seq: 2, author: 'agent', body: 'Use OAuth.' })],
    });
    vi.spyOn(api, 'closeTechnical').mockRejectedValueOnce(conflict('runner_offline'));
    vi.spyOn(api, 'restartPreview').mockResolvedValue({
      message_id: 'a1',
      messages_count: 1,
      draft_discarded: false,
      reopens_product: false,
      rounds_reverted: [],
      decisions_reverted: [],
    });
    vi.spyOn(api, 'restartIdea').mockReturnValueOnce(deferred<Idea>().promise);

    render(makeEpic({ technical_conversation_id: 'tc1', open_round: round }));
    await screen.findByText('Use OAuth.');
    await user.click(screen.getByRole('button', { name: 'Fechar refinamento' }));
    expect(await screen.findByText(RUNNER_OFFLINE_TEXT)).toBeInTheDocument();

    await user.click(screen.getByTestId('restart-from'));
    await user.click(await screen.findByRole('button', { name: /^recomeçar$/i }));
    await waitFor(() => expect(screen.queryByText(RUNNER_OFFLINE_TEXT)).not.toBeInTheDocument());
  });

  it('invalidates queryKeys.idea when Fechar refinamento succeeds', async () => {
    vi.spyOn(api, 'getIdea').mockResolvedValue(conversation);
    vi.spyOn(api, 'closeTechnical').mockResolvedValue(makeEpic({ technical_conversation_id: 'tc1', open_round: round }));

    const { client } = render(makeEpic({ technical_conversation_id: 'tc1', open_round: round }));
    const invalidate = vi.spyOn(client, 'invalidateQueries');

    await screen.findByText('Refinamento técnico do épico «Auth».');
    await user.click(screen.getByRole('button', { name: 'Fechar refinamento' }));

    await waitFor(() => expect(invalidate).toHaveBeenCalledWith({ queryKey: queryKeys.idea('tc1') }));
  });

  it('shows Tentar novamente on failed TECH_CLOSE and dispatches retryIdeaTurn', async () => {
    vi.spyOn(api, 'getIdea').mockResolvedValue({
      ...conversation,
      retry_turn_id: 't-close',
      messages: [
        ...conversation.messages,
        makeIdeaMessage({ id: 'm2', seq: 2, author: 'system', kind: 'prd_status', payload: { status: 'failed' } }),
        makeIdeaMessage({
          id: 'e-close',
          seq: 3,
          author: 'system',
          kind: 'error',
          turn_id: 't-close',
          body: 'Falha ao fechar refinamento',
        }),
      ],
    });
    const retryTurn = vi
      .spyOn(api, 'retryIdeaTurn')
      .mockResolvedValue({ ...conversation, active_turn: makeIdeaTurn({ id: 't-retry', kind: 'tech_close' }) });

    render(makeEpic({ technical_conversation_id: 'tc1', open_round: round }));
    expect(await screen.findByText('Falha ao gerar as decisões técnicas')).toBeInTheDocument();
    expect(screen.getByText('Falha ao fechar refinamento')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: /tentar novamente/i }));
    expect(retryTurn).toHaveBeenCalledWith('tc1', 't-close');
  });

  it('shows a single compact fallback notice and loads logs lazily in technical refinement', async () => {
    vi.spyOn(api, 'getIdea').mockResolvedValue({
      ...conversation,
      messages: [
        ...conversation.messages,
        makeIdeaMessage({
          id: 't-err',
          seq: 2,
          author: 'system',
          kind: 'error',
          turn_id: 't-fb',
          body: 'Falha ao gerar decisões',
        }),
      ],
    });
    vi.spyOn(api, 'getIdeaTurnFallbacks').mockResolvedValue([
      {
        turn_id: 't-fb',
        status: 'failed',
        reason_code: 'auth_invalid_or_expired',
        reason_summary: 'Credencial expirada',
        primary_model: 'claude-opus-4-6',
        title: 'Haiku',
        error: 'timeout',
        primary_logs_available: true,
        primary_logs_truncated: false,
      },
    ]);
    const logsSpy = vi
      .spyOn(api, 'getIdeaTurnFallbackLogs')
      .mockResolvedValue({ logs: 'erro técnico principal', truncated: false });

    render(makeEpic({ technical_conversation_id: 'tc1', open_round: round }));
    const notice = await screen.findByTestId('compact-fallback-notice');
    expect(notice).toHaveTextContent(
      'Modelo principal (claude-opus-4-6) falhou (Credencial expirada). O fallback para Haiku também falhou: timeout',
    );
    expect(logsSpy).not.toHaveBeenCalled();

    await user.click(within(notice).getByRole('button', { name: /tentativa principal/i }));
    expect(await screen.findByTestId('fallback-primary-logs')).toHaveTextContent('erro técnico principal');
    expect(logsSpy).toHaveBeenCalledWith('tc1', 't-fb');
  });
});

describe('TechnicalTab Criar card shortcut (AD-511)', () => {
  const refined = (overrides: Partial<Epic> = {}) =>
    makeEpic({
      technical_conversation_id: 'tc1',
      technical_summary: 'Resumo',
      technical_revision: 1,
      decisions: [decision],
      target_board_id: 'b2',
      ...overrides,
    });

  beforeEach(() => {
    vi.spyOn(api, 'listProjectRepositories').mockResolvedValue([]);
    vi.spyOn(api, 'listBoards').mockResolvedValue([makeBoard({ id: 'b2' })]);
    vi.spyOn(api, 'listEpics').mockResolvedValue([makeEpicSummary({ id: 'e1', title: 'Autenticação via GitHub' })]);
    // The card form loads the epic's decisions and requirements for its link pickers.
    vi.spyOn(api, 'getEpic').mockResolvedValue(refined());
  });

  it('opens the card form pre-filled with the epic and the decision, in the tab, on the target board', async () => {
    const create = vi.spyOn(api, 'createProjectCard').mockResolvedValue(makeCard());
    render(refined());
    await user.click(within(screen.getByRole('listitem', { name: 'Decisão D1' })).getByRole('button', { name: 'Criar card' }));
    expect(screen.getByRole('heading', { name: 'Novo card' })).toBeInTheDocument();
    expect(screen.getByLabelText(/descrição/i)).toHaveValue('Decisão D1 — OAuth do GitHub\n\n');
    await waitFor(() => expect(within(screen.getByRole('dialog')).getByLabelText(/^épico/i)).toHaveValue('e1'));
    await user.type(screen.getByLabelText(/título/i), 'Implementar OAuth');
    await user.click(screen.getByRole('button', { name: 'Salvar' }));
    expect(create).toHaveBeenCalledWith(
      'p1',
      expect.objectContaining({ epic_id: 'e1', board_id: 'b2', title: 'Implementar OAuth' }),
    );
    expect(screen.queryByRole('heading', { name: 'Novo card' })).not.toBeInTheDocument();
  });

  it('uses its own draft scope, leaving the plain board draft alone', async () => {
    writeDraft('card-form:p1:b2', { title: 'Rascunho do Kanban', description: '', epic_id: '', type: 'task' });
    render(refined());
    await user.click(screen.getByRole('button', { name: 'Criar card' }));
    expect(screen.getByLabelText(/título/i)).toHaveValue('');
    await user.type(screen.getByLabelText(/título/i), 'Meu card');
    expect(JSON.parse(localStorage.getItem(draftKey('card-form:p1:b2')) ?? '{}')).toMatchObject({
      title: 'Rascunho do Kanban',
    });
    expect(
      JSON.parse(localStorage.getItem(draftKey('card-form:p1:b2:decision:e1:D1')) ?? '{}'),
    ).toMatchObject({ title: 'Meu card', epic_id: 'e1' });
  });

  it('is offered with the round open too', async () => {
    vi.spyOn(api, 'getIdea').mockResolvedValue(conversation);
    render(refined({ open_round: round }));
    expect(await screen.findByRole('button', { name: 'Criar card' })).toBeInTheDocument();
  });

  it.each([
    ['completed', { status: 'completed' as const }],
    ['archived', { archived_at: '2026-11-02T10:00:00Z', archived_by: 'admin' }],
  ])('hides the shortcut on a %s epic', (_name, overrides) => {
    render(refined(overrides));
    expect(screen.getByRole('listitem', { name: 'Decisão D1' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Criar card' })).not.toBeInTheDocument();
  });

  it('closes the open card form when the epic is completed meanwhile', async () => {
    vi.spyOn(api, 'listProjectRepositories').mockResolvedValue([]);
    function Harness() {
      const [epic, setEpic] = useState(refined());
      return (
        <>
          <button type="button" onClick={() => setEpic(refined({ status: 'completed' }))}>
            Concluir épico
          </button>
          <TechnicalTab epic={epic} />
        </>
      );
    }
    renderWithProviders(withProject(<Harness />, project));
    await user.click(screen.getByRole('button', { name: 'Criar card' }));
    expect(screen.getByRole('heading', { name: 'Novo card' })).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Concluir épico' }));
    expect(screen.queryByRole('heading', { name: 'Novo card' })).not.toBeInTheDocument();
  });

  it('hides the shortcut on a pending decision', () => {
    render(refined({ decisions: [{ ...decision, pending: true }] }));
    expect(screen.queryByRole('button', { name: 'Criar card' })).not.toBeInTheDocument();
  });
});

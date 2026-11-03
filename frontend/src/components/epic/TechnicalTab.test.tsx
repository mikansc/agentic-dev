import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { queryKeys } from '../../hooks/useWebSocket';
import { api } from '../../services/api';
import {
  makeEpic,
  makeIdea,
  makeIdeaMessage,
  makeIdeaTurn,
  makeProject,
  renderWithProviders,
  withProject,
} from '../../test/utils';
import type { Epic, TechDecision, TechRound } from '../../types/api';
import { TechnicalTab } from './TechnicalTab';

afterEach(() => vi.restoreAllMocks());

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

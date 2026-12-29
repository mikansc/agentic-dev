import { act, screen, waitFor, within } from '@testing-library/react';
import { AxiosError, AxiosHeaders } from 'axios';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { formatDate } from '../components/tokens/TokenList';
import { applyServerEvent, queryKeys } from '../hooks/useWebSocket';
import { api } from '../services/api';
import {
  emptyPipeline,
  makeAppSettings,
  makeEpic,
  makeIdea,
  makeIdeaContext,
  makeIdeaFile,
  makeIdeaLink,
  makeIdeaMessage,
  makeIdeaTurn,
  makeProject,
} from '../test/factories';
import { renderWithProviders, setupUser, withProject } from '../test/utils';
import type { Idea, Pipeline } from '../types/api';
import { IdeaChatPage } from './IdeaChatPage';

let user: ReturnType<typeof setupUser>;

beforeEach(() => {
  user = setupUser();
});

const NOTHING_REVERTED = { rounds_reverted: [], decisions_reverted: [] };

function pipelineWithDiscover(linked = true): Pipeline {
  return { ...emptyPipeline(), discover: linked ? [{ agent_id: 'disc', chain_previous: false }] : [] };
}

function renderPage(idea: Idea, { pipeline = pipelineWithDiscover(), epic = makeEpic({ id: 'd7' }) } = {}) {
  vi.spyOn(api, 'getIdea').mockResolvedValue(idea);
  // The epic a closed idea was confirmed into, read to know whether its product can be reopened.
  vi.spyOn(api, 'getEpic').mockResolvedValue(epic);
  vi.spyOn(api, 'getPipeline').mockResolvedValue(pipeline);
  return renderWithProviders(withProject(<IdeaChatPage />, makeProject()), {
    route: `/projects/p1/discover/${idea.id}`,
    path: '/projects/:projectId/discover/:ideaId',
  });
}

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

function notFound() {
  const config = { headers: new AxiosHeaders() };
  return new AxiosError('404', 'ERR_BAD_REQUEST', config, null, {
    status: 404,
    statusText: 'Not Found',
    headers: {},
    config,
    data: { detail: 'não encontrada' },
  });
}

const input = () => screen.getByLabelText('Mensagem para o agente');
const card = () => screen.getByRole('complementary', { name: 'Detalhes da ideia' });

beforeEach(() => {
  vi.restoreAllMocks();
  vi.spyOn(api, 'getSettings').mockResolvedValue(makeAppSettings());
  vi.spyOn(api, 'getIdeaTurnFallbacks').mockResolvedValue([]);
});

describe('IdeaChatPage', () => {
  it('renders an empty state with the way back when the idea does not exist', async () => {
    vi.spyOn(api, 'getIdea').mockRejectedValue(notFound());
    vi.spyOn(api, 'getPipeline').mockResolvedValue(pipelineWithDiscover());
    renderWithProviders(withProject(<IdeaChatPage />, makeProject()), {
      route: '/projects/p1/discover/missing',
      path: '/projects/:projectId/discover/:ideaId',
    });
    expect(await screen.findByText('Ideia não encontrada')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Voltar às ideias' })).toHaveAttribute('href', '/projects/p1/discover');
  });

  it('shows "Pensando…" and blocks the input while a turn runs', async () => {
    renderPage(makeIdea({ active_turn: makeIdeaTurn(), has_active_turn: true }));
    expect(await screen.findByRole('status', { name: 'Pensando…' })).toBeInTheDocument();
    expect(input()).toBeDisabled();
    expect(screen.getByTestId('chat-input-blocked')).toHaveTextContent('Aguardando o agente…');
    expect(within(card()).getByRole('button', { name: /fechar ideia/i })).toBeDisabled();
  });

  it('renders agent text and the first user message (the idea text) as Markdown, later user text as plain text', async () => {
    renderPage(
      makeIdea({
        initial_text: '## Ideia\n\n**inicial** em markdown',
        messages: [
          makeIdeaMessage({ body: '## Ideia\n\n**inicial** em markdown' }),
          makeIdeaMessage({ id: 'm2', seq: 2, author: 'agent', body: 'Ótimo. **Quem** vai usar?\n\n- Admins\n- Membros' }),
          makeIdeaMessage({ id: 'm3', seq: 3, author: 'user', body: '**não** é markdown' }),
        ],
      }),
    );
    const strong = await screen.findByText('Quem');
    expect(strong.tagName).toBe('STRONG');
    expect(screen.getAllByRole('listitem').map((li) => li.textContent)).toEqual(['Admins', 'Membros']);
    expect(screen.getByRole('heading', { name: 'Ideia' })).toBeInTheDocument();
    expect(screen.getByText('inicial').tagName).toBe('STRONG');
    expect(screen.getByText('**não** é markdown')).toBeInTheDocument();
    expect(screen.queryByRole('status', { name: 'Pensando…' })).not.toBeInTheDocument();
  });

  it('keeps the first typed reply as plain text when the conversation has no seed of the idea text', async () => {
    renderPage(
      makeIdea({
        initial_text: 'Texto da ideia',
        messages: [
          makeIdeaMessage({ id: 'm1', seq: 1, author: 'agent', body: 'Qual o público?' }),
          makeIdeaMessage({ id: 'm2', seq: 2, author: 'user', body: '**admins** e # membros' }),
        ],
      }),
    );
    expect(await screen.findByText('**admins** e # membros')).toBeInTheDocument();
    expect(screen.queryByText('admins')).not.toBeInTheDocument();
  });

  it('sends a message and shows the turn the API started', async () => {
    const idea = makeIdea();
    const sent = vi.spyOn(api, 'sendIdeaMessage').mockResolvedValue(
      makeIdea({
        messages: [...idea.messages, makeIdeaMessage({ id: 'm2', seq: 2, body: 'Admins' })],
        active_turn: makeIdeaTurn({ id: 't2' }),
      }),
    );
    renderPage(idea);
    await user.type(await screen.findByLabelText('Mensagem para o agente'), 'Admins{Enter}');
    expect(sent).toHaveBeenCalledWith('i1', 'Admins');
    expect(await screen.findByRole('status', { name: 'Pensando…' })).toBeInTheDocument();
  });

  it('stops the running turn with "Interromper"', async () => {
    const turn = makeIdeaTurn({ id: 't9' });
    const cancel = vi.spyOn(api, 'cancelIdeaTurn').mockResolvedValue(makeIdea());
    renderPage(makeIdea({ active_turn: turn }));
    await user.click(await screen.findByRole('button', { name: /interromper/i }));
    expect(cancel).toHaveBeenCalledWith('i1', 't9');
  });

  it('offers "Reenviar" on the latest failed message only', async () => {
    const retry = vi.spyOn(api, 'retryIdeaMessage').mockResolvedValue(makeIdea({ active_turn: makeIdeaTurn() }));
    renderPage(
      makeIdea({
        messages: [
          makeIdeaMessage({ id: 'm1', seq: 1, state: 'interrupted', body: 'primeira' }),
          makeIdeaMessage({ id: 'm2', seq: 2, state: 'failed', body: 'segunda' }),
          makeIdeaMessage({ id: 'm3', seq: 3, author: 'system', kind: 'error', body: 'Runner desconectado' }),
        ],
      }),
    );
    expect(await screen.findByText('interrompida')).toBeInTheDocument();
    expect(screen.getByText('falhou')).toBeInTheDocument();
    expect(screen.getByRole('alert')).toHaveTextContent('Runner desconectado');
    const buttons = screen.getAllByRole('button', { name: /reenviar/i });
    expect(buttons).toHaveLength(1);
    await user.click(buttons[0]!);
    expect(retry).toHaveBeenCalledWith('i1', 'm2');
  });

  it('offers only "Tentar novamente" when the failed turn can be retried', async () => {
    const retryTurn = vi.spyOn(api, 'retryIdeaTurn').mockResolvedValue(makeIdea({ active_turn: makeIdeaTurn() }));
    renderPage(
      makeIdea({
        retry_turn_id: 't2',
        messages: [
          makeIdeaMessage({ id: 'm1', seq: 1, state: 'failed', turn_id: 't1', body: 'primeira' }),
          makeIdeaMessage({ id: 'e1', seq: 2, author: 'system', kind: 'error', turn_id: 't1', body: 'boom' }),
          makeIdeaMessage({ id: 'e2', seq: 3, author: 'system', kind: 'error', turn_id: 't2', body: 'Runner desconectado' }),
        ],
      }),
    );
    const buttons = await screen.findAllByRole('button', { name: /tentar novamente/i });
    expect(buttons).toHaveLength(1);
    expect(screen.getAllByRole('alert')[1]).toContainElement(buttons[0]!);
    expect(screen.queryByRole('button', { name: /reenviar/i })).not.toBeInTheDocument();
    await user.click(buttons[0]!);
    expect(retryTurn).toHaveBeenCalledWith('i1', 't2');
    expect(await screen.findByRole('status', { name: 'Pensando…' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /tentar novamente/i })).not.toBeInTheDocument();
  });

  it('hides "Tentar novamente" on a closed idea', async () => {
    renderPage(
      makeIdea({
        status: 'closed',
        retry_turn_id: 't2',
        messages: [makeIdeaMessage({ id: 'e2', seq: 2, author: 'system', kind: 'error', turn_id: 't2', body: 'boom' })],
      }),
    );
    expect(await screen.findByRole('alert')).toHaveTextContent('boom');
    expect(screen.queryByRole('button', { name: /tentar novamente/i })).not.toBeInTheDocument();
  });

  it('blocks the input while questions are pending and sends the answers', async () => {
    const answer = vi.spyOn(api, 'answerIdeaQuestions').mockResolvedValue(makeIdea({ active_turn: makeIdeaTurn() }));
    renderPage(
      makeIdea({
        messages: [
          makeIdeaMessage(),
          makeIdeaMessage({
            id: 'q1',
            seq: 2,
            author: 'agent',
            kind: 'questions',
            body: 'Antes, duas perguntas:',
            payload: {
              answered: false,
              questions: [
                {
                  header: 'Formato',
                  question: 'Qual formato?',
                  multiSelect: false,
                  options: [
                    { label: 'PDF', description: '' },
                    { label: 'CSV', description: '' },
                  ],
                },
              ],
            },
          }),
        ],
      }),
    );
    expect(await screen.findByText('Antes, duas perguntas:')).toBeInTheDocument();
    expect(screen.getByTestId('chat-input-blocked')).toHaveTextContent('Responda às perguntas acima');
    await user.click(screen.getByRole('radio', { name: 'PDF' }));
    await user.click(screen.getByRole('button', { name: /enviar respostas/i }));
    expect(answer).toHaveBeenCalledWith('i1', 'q1', [{ index: 0, selected: ['PDF'], other: null }]);
  });

  it('shows answered cards in read mode from the answers message', async () => {
    renderPage(
      makeIdea({
        messages: [
          makeIdeaMessage({
            id: 'q1',
            seq: 1,
            author: 'agent',
            kind: 'questions',
            payload: {
              answered: true,
              questions: [{ header: 'Formato', question: 'Qual?', multiSelect: false, options: [{ label: 'PDF', description: '' }, { label: 'CSV', description: '' }] }],
            },
          }),
          makeIdeaMessage({
            id: 'a1',
            seq: 2,
            kind: 'answers',
            body: 'Formato: CSV',
            payload: { question_message_id: 'q1', answers: [{ index: 0, selected: ['CSV'] }] },
          }),
        ],
      }),
    );
    const card = await screen.findByTestId('question-card-answered');
    expect(within(card).getByText('CSV')).toBeInTheDocument();
    expect(screen.queryByRole('radio')).not.toBeInTheDocument();
    expect(input()).toBeEnabled();
  });

  it('shows the missing-agent notice when the pipeline has no discover agent', async () => {
    renderPage(makeIdea(), { pipeline: pipelineWithDiscover(false) });
    const notice = await screen.findByText(/nenhum agente de discover configurado/i);
    expect(within(notice).getByRole('link')).toHaveAttribute('href', '/projects/p1/settings/pipelines');
    expect(input()).toBeDisabled();
  });

  it('shows the missing-agent notice after a 409 discover_agent_missing', async () => {
    vi.spyOn(api, 'sendIdeaMessage').mockRejectedValue(conflict('discover_agent_missing'));
    // An API without the discover field leaves the agent unknown until it answers.
    const pipeline = emptyPipeline();
    renderPage(makeIdea(), { pipeline });
    await user.type(await screen.findByLabelText('Mensagem para o agente'), 'oi{Enter}');
    expect(await screen.findByText(/nenhum agente de discover configurado/i)).toBeInTheDocument();
  });

  it('closes the idea and shows the PRD banner when it is ready', async () => {
    const generating = makeIdea({
      messages: [
        makeIdeaMessage(),
        makeIdeaMessage({ id: 's1', seq: 2, author: 'system', kind: 'prd_status', body: null, payload: { status: 'generating' } }),
      ],
      active_turn: makeIdeaTurn({ id: 't2', kind: 'close' }),
    });
    const close = vi.spyOn(api, 'closeIdea').mockResolvedValue(generating);
    const { client } = renderPage(makeIdea());
    await screen.findByText('Exportar relatórios em PDF');
    await user.click(within(card()).getByRole('button', { name: /fechar ideia/i }));
    expect(close).toHaveBeenCalledWith('i1');
    expect(await screen.findByText('Gerando PRD…')).toBeInTheDocument();
    expect(screen.getByRole('status', { name: 'Gerando PRD…' })).toBeInTheDocument();

    const ready = makeIdea({
      messages: [
        makeIdeaMessage(),
        makeIdeaMessage({ id: 's1', seq: 2, author: 'system', kind: 'prd_status', body: null, payload: { status: 'ready' } }),
      ],
      draft: { title: 'Exportar PDF', objective: 'Relatórios', prd: '# PRD', drafted_at: '2026-10-28T11:00:00Z' },
    });
    client.setQueryData(['idea', 'i1'], ready);
    expect(await screen.findByText('PRD gerado.')).toBeInTheDocument();
    for (const link of screen.getAllByRole('link', { name: /revisar/i })) {
      expect(link).toHaveAttribute('href', '/projects/p1/discover/i1/review');
    }
  });

  it('replaces the input with a read-only banner once closed', async () => {
    renderPage(makeIdea({ status: 'closed', epic_id: 'd7' }));
    const banner = await screen.findByTestId('read-only-banner');
    expect(within(banner).getByRole('link', { name: 'Ver épico' })).toHaveAttribute(
      'href',
      '/projects/p1/epics/d7',
    );
    expect(screen.queryByLabelText('Mensagem para o agente')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /fechar ideia/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /descartar/i })).not.toBeInTheDocument();
  });

  it('asks for confirmation before discarding', async () => {
    const discard = vi.spyOn(api, 'discardIdea').mockResolvedValue(makeIdea({ status: 'discarded' }));
    renderPage(makeIdea());
    await screen.findByText('Exportar relatórios em PDF');
    await user.click(within(card()).getByRole('button', { name: /^descartar$/i }));
    expect(discard).not.toHaveBeenCalled();
    const dialog = screen.getByRole('dialog', { name: 'Descartar ideia?' });
    await user.click(within(dialog).getByRole('button', { name: 'Descartar ideia' }));
    expect(discard).toHaveBeenCalledWith('i1');
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(await screen.findByTestId('read-only-banner')).toHaveTextContent(/descartada/i);
  });

  describe('awaiting the refinement', () => {
    const awaiting = (overrides: Partial<Idea> = {}) =>
      makeIdea({
        status: 'awaiting',
        messages: [],
        started_at: null,
        initial_text: 'Quero exportar\nrelatórios em PDF',
        ...overrides,
      });

    it('shows the text highlighted, blocks the chat with the reason and keeps closing unavailable', async () => {
      renderPage(awaiting());
      expect(await screen.findByTestId('idea-initial-text')).toHaveTextContent('Quero exportar relatórios em PDF');
      expect(screen.getByTestId('awaiting-guidance')).toHaveTextContent(/agente ainda não foi acionado/i);
      expect(screen.getByTestId('awaiting-guidance')).toHaveTextContent(/inicie o refinamento/i);
      expect(within(card()).getByText('Aguardando refinamento')).toBeInTheDocument();
      expect(input()).toBeDisabled();
      expect(screen.getByTestId('chat-input-blocked')).toHaveTextContent(
        'Inicie o refinamento para conversar com o agente',
      );
      expect(screen.getByRole('button', { name: 'Enviar' })).toBeDisabled();
      const close = within(card()).getByRole('button', { name: /fechar ideia/i });
      expect(close).toBeDisabled();
      expect(close).toHaveAccessibleDescription(/só fica disponível depois que o refinamento começa/i);
      expect(within(card()).getByRole('button', { name: /^descartar$/i })).toBeEnabled();
      expect(screen.getByRole('button', { name: /^editar$/i })).toBeEnabled();
      expect(screen.queryByRole('log', { name: 'Conversa com o agente' })).not.toBeInTheDocument();
    });

    it('does not explain the closing of an idea already in refinement, and keeps it enabled', async () => {
      renderPage(makeIdea());
      await screen.findByText('Exportar relatórios em PDF');
      expect(within(card()).getByRole('button', { name: /fechar ideia/i })).toBeEnabled();
      expect(screen.queryByTestId('close-unavailable')).not.toBeInTheDocument();
      expect(screen.queryByRole('button', { name: /^editar$/i })).not.toBeInTheDocument();
    });

    it('edits the text, updating the title shown in the header and the list', async () => {
      const update = vi.spyOn(api, 'updateIdeaText').mockResolvedValue(
        awaiting({ initial_text: 'Importar planilhas', title: 'Importar planilhas', context_revision: 1 }),
      );
      const { container } = renderPage(awaiting({ title: 'Quero exportar' }));
      await user.click(await screen.findByRole('button', { name: /^editar$/i }));
      const box = screen.getByRole('textbox', { name: 'Texto da ideia' });
      await user.clear(box);
      await user.click(box);
      await user.paste('Importar planilhas');
      await user.click(screen.getByRole('button', { name: 'Salvar' }));
      expect(update).toHaveBeenCalledWith('i1', 'Importar planilhas', 0);
      await waitFor(() => expect(screen.getByTestId('idea-initial-text')).toHaveTextContent('Importar planilhas'));
      expect(within(container.querySelector('header')!).getByRole('heading', { name: 'Importar planilhas' })).toBeInTheDocument();
    });

    it('shows another participant\'s edit, text and title, without reloading', async () => {
      const { client, container } = renderPage(awaiting({ title: 'Quero exportar' }));
      expect(await screen.findByTestId('idea-initial-text')).toHaveTextContent('Quero exportar relatórios em PDF');
      act(() => {
        client.setQueryData(
          ['idea', 'i1'],
          awaiting({ initial_text: 'Texto novo da outra pessoa', title: 'Texto novo da outra pessoa', context_revision: 1 }),
        );
      });
      expect(await screen.findByTestId('idea-initial-text')).toHaveTextContent('Texto novo da outra pessoa');
      expect(within(container.querySelector('header')!).getByRole('heading', { name: 'Texto novo da outra pessoa' })).toBeInTheDocument();
    });

    it('turns to consultation with the draft when the save finds the refinement started', async () => {
      vi.spyOn(api, 'updateIdeaText').mockRejectedValue(conflict('idea_already_started'));
      const { client } = renderPage(awaiting());
      await user.click(await screen.findByRole('button', { name: /^editar$/i }));
      const box = screen.getByRole('textbox', { name: 'Texto da ideia' });
      await user.clear(box);
      await user.click(box);
      await user.paste('Meu rascunho');
      // The server already moved on: the refetch the failed save asks for reads the started idea.
      vi.spyOn(api, 'getIdea').mockResolvedValue(makeIdea({ initial_text: 'Quero exportar\nrelatórios em PDF' }));
      await user.click(screen.getByRole('button', { name: 'Salvar' }));
      const notice = await screen.findByTestId('idea-edit-lost');
      expect(screen.getByTestId('idea-lost-draft')).toHaveTextContent('Meu rascunho');
      expect(notice).toHaveTextContent(/não pode mais ser alterado/i);
      await waitFor(() => expect(screen.queryByTestId('idea-initial-text')).not.toBeInTheDocument());
      expect(screen.queryByRole('button', { name: /^editar$/i })).not.toBeInTheDocument();
      expect(client.getQueryData<Idea>(['idea', 'i1'])?.status).toBe('refining');
      await user.click(within(notice).getByRole('button', { name: 'Dispensar aviso' }));
      expect(screen.queryByTestId('idea-edit-lost')).not.toBeInTheDocument();
    });

    it('turns to consultation when the update event brings the idea out of awaiting during the edit', async () => {
      const { client } = renderPage(awaiting());
      await user.click(await screen.findByRole('button', { name: /^editar$/i }));
      const box = screen.getByRole('textbox', { name: 'Texto da ideia' });
      await user.clear(box);
      await user.click(box);
      await user.paste('Meu rascunho');
      act(() => {
        client.setQueryData(['idea', 'i1'], makeIdea({ initial_text: 'Quero exportar\nrelatórios em PDF' }));
      });
      expect(await screen.findByTestId('idea-edit-lost')).toBeInTheDocument();
      expect(screen.getByTestId('idea-lost-draft')).toHaveTextContent('Meu rascunho');
      expect(screen.queryByRole('textbox', { name: 'Texto da ideia' })).not.toBeInTheDocument();
    });

    it('keeps the draft and shows the current text when another person changed it during the edit', async () => {
      vi.spyOn(api, 'updateIdeaText').mockRejectedValue(conflict('idea_changed'));
      renderPage(awaiting());
      vi.spyOn(api, 'getIdea').mockResolvedValue(awaiting({ initial_text: 'Texto da outra pessoa', context_revision: 4 }));
      await user.click(await screen.findByRole('button', { name: /^editar$/i }));
      const box = screen.getByRole('textbox', { name: 'Texto da ideia' });
      await user.clear(box);
      await user.click(box);
      await user.paste('Meu rascunho');
      await user.click(screen.getByRole('button', { name: 'Salvar' }));
      expect(await screen.findByTestId('idea-conflict')).toHaveTextContent('Texto da outra pessoa');
      expect(screen.getByRole('textbox', { name: 'Texto da ideia' })).toHaveValue('Meu rascunho');
    });

    it('does not offer the discard of a reopened product', async () => {
      renderPage(awaiting({ epic_id: 'd7' }));
      await screen.findByTestId('idea-initial-text');
      expect(within(card()).queryByRole('button', { name: /^descartar$/i })).not.toBeInTheDocument();
    });

    it('asks for a confirmation that says the agent was never called, then leaves it read-only', async () => {
      const discard = vi.spyOn(api, 'discardIdea').mockResolvedValue(awaiting({ status: 'discarded' }));
      renderPage(awaiting());
      await screen.findByTestId('idea-initial-text');
      await user.click(within(card()).getByRole('button', { name: /^descartar$/i }));
      expect(discard).not.toHaveBeenCalled();
      const dialog = screen.getByRole('dialog', { name: 'Descartar ideia?' });
      expect(dialog).toHaveTextContent(/ainda não foi enviada ao agente/i);
      expect(dialog).not.toHaveTextContent(/sai do refinamento/i);
      await user.click(within(dialog).getByRole('button', { name: 'Descartar ideia' }));
      expect(discard).toHaveBeenCalledWith('i1');
      expect(await screen.findByTestId('read-only-banner')).toHaveTextContent(/descartada/i);
      expect(screen.queryByLabelText('Mensagem para o agente')).not.toBeInTheDocument();
    });

    it('keeps the registered text readable once the awaiting idea is discarded', async () => {
      renderPage(awaiting({ status: 'discarded', discarded_at: '2026-10-29T10:00:00Z' }));
      expect(await screen.findByTestId('read-only-banner')).toHaveTextContent(/descartada/i);
      expect(screen.getByTestId('idea-initial-text')).toHaveTextContent('Quero exportar relatórios em PDF');
      expect(screen.queryByTestId('awaiting-guidance')).not.toBeInTheDocument();
      expect(screen.queryByRole('button', { name: /^editar$/i })).not.toBeInTheDocument();
      expect(screen.queryByRole('log', { name: 'Conversa com o agente' })).not.toBeInTheDocument();
    });

    it('keeps the confirmation of a refining idea for the ones already started', async () => {
      renderPage(makeIdea());
      await screen.findByText('Exportar relatórios em PDF');
      await user.click(within(card()).getByRole('button', { name: /^descartar$/i }));
      expect(screen.getByRole('dialog', { name: 'Descartar ideia?' })).toHaveTextContent(/sai do refinamento/i);
    });
  });

  describe('Iniciar refinamento', () => {
    const awaiting = (overrides: Partial<Idea> = {}) =>
      makeIdea({
        status: 'awaiting',
        messages: [],
        started_at: null,
        initial_text: 'Quero exportar relatórios em PDF',
        context_revision: 3,
        ...overrides,
      });
    const started = (overrides: Partial<Idea> = {}) =>
      makeIdea({
        status: 'refining',
        initial_text: 'Quero exportar relatórios em PDF',
        context_revision: 3,
        messages: [makeIdeaMessage({ author: 'user', body: 'Quero exportar relatórios em PDF' })],
        active_turn: makeIdeaTurn(),
        has_active_turn: true,
        ...overrides,
      });
    const refusal = (code: string, extra: object = {}) => {
      const config = { headers: new AxiosHeaders() };
      return new AxiosError('409', 'ERR_BAD_REQUEST', config, null, {
        status: 409,
        statusText: 'Conflict',
        headers: {},
        config,
        data: { detail: code, code, ...extra },
      });
    };
    const panelStart = () => within(screen.getByRole('region', { name: 'Texto da ideia' })).getByRole('button', { name: 'Iniciar refinamento' });
    const cardStart = () => within(card()).getByRole('button', { name: 'Iniciar refinamento' });
    const dialog = () => screen.getByRole('dialog', { name: 'Iniciar refinamento' });
    const confirm = () => within(dialog()).getByRole('button', { name: 'Iniciar refinamento' });
    const deferred = <T,>() => {
      let resolve!: (value: T) => void;
      const promise = new Promise<T>((r) => {
        resolve = r;
      });
      return { promise, resolve };
    };

    it('offers the start highlighted in the text panel and in the actions of the side card, both enabled', async () => {
      renderPage(awaiting());
      await screen.findByTestId('idea-initial-text');
      expect(panelStart()).toBeEnabled();
      expect(cardStart()).toBeEnabled();
      expect(screen.queryByTestId('start-unavailable')).not.toBeInTheDocument();
      expect(within(card()).getByRole('button', { name: /fechar ideia/i })).toBeDisabled();
    });

    it('does not offer the start once the refinement began', async () => {
      renderPage(started());
      await screen.findByText('Quero exportar relatórios em PDF');
      expect(screen.queryByRole('button', { name: 'Iniciar refinamento' })).not.toBeInTheDocument();
    });

    it.each([
      ['the panel', panelStart],
      ['the side card', cardStart],
    ])('opens the confirmation from %s without calling the API, and cancelling changes nothing', async (_, button) => {
      const start = vi.spyOn(api, 'startIdeaRefinement');
      renderPage(
        awaiting({
          context: makeIdeaContext(
            [makeIdeaFile({ name: 'requisitos.md', byte_size: 2048 })],
            [makeIdeaLink({ url: 'https://exemplo.com/docs', title: 'Documentação' })],
          ),
        }),
      );
      await screen.findByTestId('idea-initial-text');
      await user.click(button());
      expect(dialog()).toHaveTextContent('Quero exportar relatórios em PDF');
      expect(dialog()).toHaveTextContent('requisitos.md');
      expect(dialog()).toHaveTextContent('Documentação');
      await user.click(within(dialog()).getByRole('button', { name: 'Cancelar' }));
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
      expect(start).not.toHaveBeenCalled();
      expect(screen.getByTestId('idea-initial-text')).toBeInTheDocument();
    });

    it('starts with the revision of the summary, shows the text as the first message and the agent working', async () => {
      const start = vi.spyOn(api, 'startIdeaRefinement').mockResolvedValue(started());
      renderPage(awaiting());
      await screen.findByTestId('idea-initial-text');
      await user.click(panelStart());
      await user.click(confirm());
      expect(start).toHaveBeenCalledWith('i1', 3);
      expect(await screen.findByRole('status', { name: 'Pensando…' })).toBeInTheDocument();
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
      expect(screen.queryByTestId('idea-initial-text')).not.toBeInTheDocument();
      expect(within(screen.getByRole('log', { name: 'Conversa com o agente' })).getByText('Quero exportar relatórios em PDF')).toBeInTheDocument();
      expect(within(card()).getByText('Em refinamento')).toBeInTheDocument();
      expect(screen.queryByTestId('start-notice')).not.toBeInTheDocument();
    });

    it('disables the confirmation while the request runs, so a double click sends one start', async () => {
      const answer = deferred<Idea>();
      const start = vi.spyOn(api, 'startIdeaRefinement').mockReturnValue(answer.promise);
      renderPage(awaiting());
      await screen.findByTestId('idea-initial-text');
      await user.click(panelStart());
      await user.dblClick(confirm());
      expect(start).toHaveBeenCalledTimes(1);
      expect(confirm()).toBeDisabled();
      await act(async () => answer.resolve(started()));
      await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
      expect(start).toHaveBeenCalledTimes(1);
    });

    it('keeps the dialog on the new summary when the idea changed, and confirms it with the new revision', async () => {
      const start = vi
        .spyOn(api, 'startIdeaRefinement')
        .mockRejectedValueOnce(refusal('idea_changed'))
        .mockResolvedValueOnce(started({ context_revision: 4 }));
      renderPage(awaiting());
      await screen.findByTestId('idea-initial-text');
      await user.click(panelStart());
      vi.spyOn(api, 'getIdea').mockResolvedValue(
        awaiting({
          initial_text: 'Texto novo da outra pessoa',
          context_revision: 4,
          context: makeIdeaContext([makeIdeaFile({ name: 'novo.md', byte_size: 100 })]),
        }),
      );
      await user.click(confirm());
      expect(await within(dialog()).findByTestId('start-changed')).toBeInTheDocument();
      expect(within(dialog()).getByTestId('start-text')).toHaveTextContent('Texto novo da outra pessoa');
      expect(dialog()).toHaveTextContent('novo.md');
      expect(within(dialog()).queryByRole('alert')).not.toBeInTheDocument();
      expect(start).toHaveBeenCalledTimes(1);
      await user.click(confirm());
      expect(start).toHaveBeenLastCalledWith('i1', 4);
      await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    });

    it.each([
      ['runner_offline', undefined, /Runner offline: conecte um Runner ao projeto/],
      ['runner_outdated', undefined, /Runner está desatualizado/],
      ['discover_agent_missing', undefined, /Nenhum agente de Discover configurado/],
      [
        'repo_access_denied',
        { repositories: [{ repo_url: 'https://github.com/acme/api', label: 'acme/api' }] },
        /Você não tem acesso no GitHub a: acme\/api/,
      ],
    ])('shows the %s refusal in the dialog while the idea keeps waiting, untouched', async (code, extra, text) => {
      vi.spyOn(api, 'startIdeaRefinement').mockRejectedValue(refusal(code, extra));
      const { client } = renderPage(awaiting());
      await screen.findByTestId('idea-initial-text');
      await user.click(panelStart());
      await user.click(confirm());
      expect(await within(dialog()).findByRole('alert')).toHaveTextContent(text);
      expect(client.getQueryData<Idea>(['idea', 'i1'])?.status).toBe('awaiting');
      expect(screen.getByTestId('idea-initial-text')).toHaveTextContent('Quero exportar relatórios em PDF');
      expect(screen.queryByTestId('start-notice')).not.toBeInTheDocument();
      expect(confirm()).toBeEnabled();
    });

    it('closes the dialog, warns and turns to consultation when someone else started first', async () => {
      vi.spyOn(api, 'startIdeaRefinement').mockRejectedValue(refusal('idea_already_started'));
      renderPage(awaiting());
      await screen.findByTestId('idea-initial-text');
      await user.click(panelStart());
      vi.spyOn(api, 'getIdea').mockResolvedValue(started({ active_turn: null, has_active_turn: false }));
      await user.click(confirm());
      expect(await screen.findByTestId('start-notice')).toHaveTextContent('Outra pessoa iniciou o refinamento');
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
      await waitFor(() => expect(screen.queryByTestId('idea-initial-text')).not.toBeInTheDocument());
      expect(screen.queryByRole('button', { name: 'Iniciar refinamento' })).not.toBeInTheDocument();
      expect(screen.queryByRole('button', { name: /^editar$/i })).not.toBeInTheDocument();
      expect(screen.getAllByTestId('start-notice')).toHaveLength(1);
    });

    it('warns once, without a request of its own, when the update event brings the idea out of awaiting', async () => {
      const { client } = renderPage(awaiting());
      await screen.findByTestId('idea-initial-text');
      act(() => {
        client.setQueryData(['idea', 'i1'], started());
      });
      expect(await screen.findByTestId('start-notice')).toHaveTextContent('Outra pessoa iniciou o refinamento');
      expect(screen.getAllByTestId('start-notice')).toHaveLength(1);
    });

    it('closes an open confirmation and warns when the idea starts under it', async () => {
      const { client } = renderPage(awaiting());
      await screen.findByTestId('idea-initial-text');
      await user.click(cardStart());
      act(() => {
        client.setQueryData(['idea', 'i1'], started());
      });
      expect(await screen.findByTestId('start-notice')).toBeInTheDocument();
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    });

    it('does not take its own start for another person\'s when the event arrives before the answer', async () => {
      const answer = deferred<Idea>();
      vi.spyOn(api, 'startIdeaRefinement').mockReturnValue(answer.promise);
      const { client } = renderPage(awaiting());
      await screen.findByTestId('idea-initial-text');
      await user.click(panelStart());
      await user.click(confirm());
      act(() => {
        client.setQueryData(['idea', 'i1'], started());
      });
      await act(async () => answer.resolve(started()));
      expect(await screen.findByRole('status', { name: 'Pensando…' })).toBeInTheDocument();
      expect(screen.queryByTestId('start-notice')).not.toBeInTheDocument();
    });

    it('closes the confirmation and says the idea was discarded when someone discards it meanwhile', async () => {
      const { client } = renderPage(awaiting());
      await screen.findByTestId('idea-initial-text');
      await user.click(panelStart());
      act(() => {
        client.setQueryData(['idea', 'i1'], awaiting({ status: 'discarded', discarded_at: '2026-10-29T10:00:00Z' }));
      });
      expect(await screen.findByTestId('start-notice')).toHaveTextContent('descartada por outra pessoa');
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    });

    it('makes the start unavailable, with guidance, when the project has no discover agent', async () => {
      const start = vi.spyOn(api, 'startIdeaRefinement');
      renderPage(awaiting(), { pipeline: pipelineWithDiscover(false) });
      await screen.findByTestId('idea-initial-text');
      await waitFor(() => expect(panelStart()).toBeDisabled());
      expect(cardStart()).toBeDisabled();
      expect(panelStart()).toHaveAccessibleDescription(/Configure um agente em Propriedades/);
      expect(cardStart()).toHaveAccessibleDescription(/Configure um agente em Propriedades/);
      await user.click(panelStart());
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
      expect(start).not.toHaveBeenCalled();
    });

    it('holds the start while the text edit is open, and gives it back when the edit is cancelled', async () => {
      renderPage(awaiting());
      await user.click(await screen.findByRole('button', { name: /^editar$/i }));
      expect(panelStart()).toBeDisabled();
      expect(cardStart()).toBeDisabled();
      expect(panelStart()).toHaveAccessibleDescription(/Salve ou cancele a edição/);
      await user.click(screen.getByRole('button', { name: 'Cancelar' }));
      expect(panelStart()).toBeEnabled();
      expect(cardStart()).toBeEnabled();
    });

    it('warns that someone else started it after an idea_changed refusal the person cancelled', async () => {
      vi.spyOn(api, 'startIdeaRefinement').mockRejectedValue(refusal('idea_changed'));
      const { client } = renderPage(awaiting());
      await screen.findByTestId('idea-initial-text');
      await user.click(panelStart());
      vi.spyOn(api, 'getIdea').mockResolvedValue(awaiting({ initial_text: 'Texto novo da outra pessoa', context_revision: 4 }));
      await user.click(confirm());
      expect(await within(dialog()).findByTestId('start-changed')).toBeInTheDocument();
      await user.click(within(dialog()).getByRole('button', { name: 'Cancelar' }));
      act(() => {
        client.setQueryData(['idea', 'i1'], started({ context_revision: 4 }));
      });
      expect(await screen.findByTestId('start-notice')).toHaveTextContent('Outra pessoa iniciou o refinamento');
    });

    it('warns that someone else started it while the dialog stays open on the summary refreshed by idea_changed', async () => {
      vi.spyOn(api, 'startIdeaRefinement').mockRejectedValue(refusal('idea_changed'));
      const { client } = renderPage(awaiting());
      await screen.findByTestId('idea-initial-text');
      await user.click(cardStart());
      vi.spyOn(api, 'getIdea').mockResolvedValue(awaiting({ context_revision: 4 }));
      await user.click(confirm());
      expect(await within(dialog()).findByTestId('start-changed')).toBeInTheDocument();
      act(() => {
        client.setQueryData(['idea', 'i1'], started({ context_revision: 4 }));
      });
      expect(await screen.findByTestId('start-notice')).toHaveTextContent('Outra pessoa iniciou o refinamento');
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    });

    it('gives the start back after a discover_agent_missing refusal once the pipeline has the agent', async () => {
      const start = vi.spyOn(api, 'startIdeaRefinement').mockRejectedValue(refusal('discover_agent_missing'));
      renderPage(awaiting());
      await screen.findByTestId('idea-initial-text');
      await user.click(panelStart());
      await user.click(confirm());
      expect(await within(dialog()).findByRole('alert')).toHaveTextContent(/Nenhum agente de Discover configurado/);
      await user.click(within(dialog()).getByRole('button', { name: 'Cancelar' }));
      expect(panelStart()).toBeEnabled();
      expect(cardStart()).toBeEnabled();
      expect(panelStart()).not.toHaveAccessibleDescription(/Configure um agente em Propriedades/);
      await user.click(cardStart());
      expect(dialog()).toBeInTheDocument();
      expect(start).toHaveBeenCalledTimes(1);
    });

    it('re-reads the pipeline after a discover_agent_missing refusal and holds the start while it has no agent', async () => {
      vi.spyOn(api, 'startIdeaRefinement').mockRejectedValue(refusal('discover_agent_missing'));
      renderPage(awaiting());
      await screen.findByTestId('idea-initial-text');
      await user.click(panelStart());
      vi.spyOn(api, 'getPipeline').mockResolvedValue(pipelineWithDiscover(false));
      await user.click(confirm());
      expect(await within(dialog()).findByRole('alert')).toHaveTextContent(/Nenhum agente de Discover configurado/);
      await user.click(within(dialog()).getByRole('button', { name: 'Cancelar' }));
      await waitFor(() => expect(panelStart()).toBeDisabled());
      expect(cardStart()).toBeDisabled();
      expect(panelStart()).toHaveAccessibleDescription(/Configure um agente em Propriedades/);
    });
  });

  it('cancels the discard without calling the API', async () => {
    const discard = vi.spyOn(api, 'discardIdea');
    renderPage(makeIdea());
    await screen.findByText('Exportar relatórios em PDF');
    await user.click(within(card()).getByRole('button', { name: /^descartar$/i }));
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Cancelar' }));
    expect(discard).not.toHaveBeenCalled();
  });

  it('keeps the idea actions in the side card, not in the header', async () => {
    const { container } = renderPage(makeIdea());
    await screen.findByText('Exportar relatórios em PDF');
    expect(within(card()).getByRole('button', { name: /fechar ideia/i })).toBeInTheDocument();
    expect(within(card()).getByRole('button', { name: /^descartar$/i })).toBeInTheDocument();
    const header = container.querySelector('header')!;
    expect(within(header).getByRole('heading', { name: 'Exportar relatórios em PDF' })).toBeInTheDocument();
    // The only action in the header is the rename of the title; closing and discarding stay in the card.
    expect(within(header).getAllByRole('button').map((b) => b.getAttribute('aria-label'))).toEqual([
      'Editar título da ideia',
    ]);
  });

  it('shows "Revisar PRD" in the side card when a draft exists', async () => {
    renderPage(
      makeIdea({ draft: { title: 'Exportar PDF', objective: 'Relatórios', prd: '# PRD', drafted_at: '2026-10-28T11:00:00Z' } }),
    );
    await screen.findByText('Exportar relatórios em PDF');
    expect(within(card()).getByRole('link', { name: /revisar prd/i })).toHaveAttribute(
      'href',
      '/projects/p1/discover/i1/review',
    );
  });

  it('shows the status and the creation/update dates in the side card', async () => {
    renderPage(makeIdea({ created_at: '2026-10-20T09:00:00Z', updated_at: '2026-10-28T15:30:00Z' }));
    await screen.findByText('Exportar relatórios em PDF');
    const side = within(card());
    expect(side.getByText('Em refinamento')).toBeInTheDocument();
    expect(side.getByText('Criada em')).toBeInTheDocument();
    expect(side.getByText('Atualizada em')).toBeInTheDocument();
    expect(side.getByText(formatDate('2026-10-20T09:00:00Z'))).toHaveAttribute('dateTime', '2026-10-20T09:00:00Z');
    expect(side.getByText(formatDate('2026-10-28T15:30:00Z'))).toHaveAttribute('dateTime', '2026-10-28T15:30:00Z');
  });

  it('shows "Ver épico" and no actions in the card of a closed idea', async () => {
    renderPage(makeIdea({ status: 'closed', epic_id: 'd7' }));
    await screen.findByTestId('read-only-banner');
    const side = within(card());
    expect(side.getByText('Fechada')).toBeInTheDocument();
    expect(side.getByRole('link', { name: /ver épico/i })).toHaveAttribute('href', '/projects/p1/epics/d7');
    expect(side.queryByRole('button')).not.toBeInTheDocument();
  });

  it('shows the status and dates but no actions for a discarded idea', async () => {
    renderPage(makeIdea({ status: 'discarded' }));
    await screen.findByTestId('read-only-banner');
    const side = within(card());
    expect(side.getByText('Descartada')).toBeInTheDocument();
    expect(side.getByText('Criada em')).toBeInTheDocument();
    expect(side.queryByRole('button')).not.toBeInTheDocument();
    expect(side.queryByRole('link')).not.toBeInTheDocument();
  });

  it('updates the card date after a mutation returns a newer idea', async () => {
    const idea = makeIdea();
    vi.spyOn(api, 'sendIdeaMessage').mockResolvedValue(makeIdea({ updated_at: '2026-10-29T08:45:00Z' }));
    renderPage(idea);
    await user.type(await screen.findByLabelText('Mensagem para o agente'), 'Admins{Enter}');
    expect(await within(card()).findByText(formatDate('2026-10-29T08:45:00Z'))).toBeInTheDocument();
  });

  describe('Recomeçar daqui', () => {
    const conversation = () => [
      makeIdeaMessage({ id: 'u1', seq: 1, body: 'Quero exportar PDF' }),
      makeIdeaMessage({ id: 'a1', seq: 2, author: 'agent', body: 'Quem vai usar?' }),
      makeIdeaMessage({ id: 'u2', seq: 3, body: 'Admins' }),
      makeIdeaMessage({ id: 'a2', seq: 4, author: 'agent', body: 'Entendido.' }),
    ];
    const restartButtons = () => screen.queryAllByRole('button', { name: /recomeçar daqui/i });

    it('offers it on every agent reply, including the last one, and not on user messages', async () => {
      renderPage(makeIdea({ messages: conversation() }));
      await screen.findByText('Entendido.');
      expect(restartButtons()).toHaveLength(2);
    });

    it('hides it on every reply while a turn runs', async () => {
      renderPage(makeIdea({ messages: conversation(), active_turn: makeIdeaTurn(), has_active_turn: true }));
      await screen.findByText('Entendido.');
      expect(restartButtons()).toHaveLength(0);
    });

    it('offers it on a closed idea whose epic is in planning', async () => {
      renderPage(makeIdea({ messages: conversation(), status: 'closed', epic_id: 'd7' }));
      await screen.findByText('Entendido.');
      await waitFor(() => expect(restartButtons()).toHaveLength(2));
      expect(api.getEpic).toHaveBeenCalledWith('p1', 'd7');
    });

    it.each(['preparing', 'prepare_failed', 'executing', 'completed'] as const)(
      'hides it on a closed idea whose epic is %s',
      async (status) => {
        renderPage(makeIdea({ messages: conversation(), status: 'closed', epic_id: 'd7' }), {
          epic: makeEpic({ id: 'd7', status }),
        });
        await screen.findByText('Entendido.');
        await waitFor(() => expect(api.getEpic).toHaveBeenCalled());
        expect(restartButtons()).toHaveLength(0);
      },
    );

    it('hides it on a closed idea whose epic is archived or already in review', async () => {
      const closed = makeIdea({ messages: conversation(), status: 'closed', epic_id: 'd7' });
      const { unmount } = renderPage(closed, { epic: makeEpic({ id: 'd7', archived_at: '2026-10-29T10:00:00Z' }) });
      await screen.findByText('Entendido.');
      await waitFor(() => expect(api.getEpic).toHaveBeenCalled());
      expect(restartButtons()).toHaveLength(0);
      unmount();

      renderPage(closed, { epic: makeEpic({ id: 'd7', product_in_review: true }) });
      await screen.findByText('Entendido.');
      await waitFor(() => expect(api.getEpic).toHaveBeenCalled());
      expect(restartButtons()).toHaveLength(0);
    });

    it('offers no discard on the reopened idea of an epic, only the way to it', async () => {
      renderPage(makeIdea({ messages: conversation(), epic_id: 'd7' }));
      await screen.findByText('Entendido.');
      const side = within(card());
      expect(side.getByRole('link', { name: /ver épico/i })).toHaveAttribute('href', '/projects/p1/epics/d7');
      expect(side.queryByRole('button', { name: /descartar/i })).not.toBeInTheDocument();
    });

    it('hides it on a discarded idea', async () => {
      renderPage(makeIdea({ messages: conversation(), status: 'discarded', discarded_at: '2026-10-29T10:00:00Z' }));
      await screen.findByText('Entendido.');
      expect(restartButtons()).toHaveLength(0);
    });

    it('confirms in the dialog and then shows only the active messages', async () => {
      const messages = conversation();
      renderPage(makeIdea({ messages }));
      await screen.findByText('Entendido.');
      vi.spyOn(api, 'restartPreview').mockResolvedValue({ message_id: 'a2', messages_count: 1, draft_discarded: false, reopens_product: false, ...NOTHING_REVERTED });
      const restarted = makeIdea({ messages: messages.slice(0, 3), active_turn: makeIdeaTurn(), has_active_turn: true });
      const restart = vi.spyOn(api, 'restartIdea').mockResolvedValue(restarted);
      vi.mocked(api.getIdea).mockResolvedValue(restarted);

      await user.click(restartButtons()[1]!);
      const dialog = await screen.findByRole('dialog');
      expect(await within(dialog).findByText('1 mensagem será arquivada.')).toBeInTheDocument();
      await user.click(within(dialog).getByRole('button', { name: /^recomeçar$/i }));

      expect(restart).toHaveBeenCalledWith('i1', 'a2');
      await waitFor(() => expect(screen.queryByText('Entendido.')).not.toBeInTheDocument());
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
      expect(screen.getByText('Admins')).toBeInTheDocument();
      expect(restartButtons()).toHaveLength(0);
    });
  });

  describe('Limpeza de erros transientes e retry de fechamento', () => {
    const deferred = <T,>() => {
      let resolve!: (value: T) => void;
      let reject!: (reason?: unknown) => void;
      const promise = new Promise<T>((res, rej) => {
        resolve = res;
        reject = rej;
      });
      return { promise, resolve, reject };
    };

    const RUNNER_OFFLINE_TEXT = 'Runner offline: conecte um runner ao projeto para continuar.';
    const TURN_IN_PROGRESS_TEXT = 'O agente ainda está respondendo. Aguarde o fim do turno.';

    it('clears lastError immediately when sending a new message and only shows a new error if it fails', async () => {
      vi.spyOn(api, 'closeIdea').mockRejectedValueOnce(conflict('runner_offline'));
      const pendingSend = deferred<Idea>();
      vi.spyOn(api, 'sendIdeaMessage').mockReturnValueOnce(pendingSend.promise);

      renderPage(makeIdea());
      await screen.findByText('Exportar relatórios em PDF');
      await user.click(within(card()).getByRole('button', { name: /fechar ideia/i }));
      expect(await screen.findByText(RUNNER_OFFLINE_TEXT)).toBeInTheDocument();

      await user.type(input(), 'Nova mensagem{Enter}');
      await waitFor(() => expect(screen.queryByText(RUNNER_OFFLINE_TEXT)).not.toBeInTheDocument());

      pendingSend.reject(conflict('turn_in_progress'));
      expect(await screen.findByText(TURN_IN_PROGRESS_TEXT)).toBeInTheDocument();
    });

    it('clears lastError immediately when starting close, retry, retryTurn, answer, cancel and restart', async () => {
      // 1. send fails -> close clears immediately while pending
      vi.spyOn(api, 'sendIdeaMessage').mockRejectedValueOnce(conflict('runner_offline'));
      const pendingClose = deferred<Idea>();
      vi.spyOn(api, 'closeIdea').mockReturnValueOnce(pendingClose.promise);

      const first = renderPage(makeIdea());
      await user.type(await screen.findByLabelText('Mensagem para o agente'), 'oi{Enter}');
      expect(await screen.findByText(RUNNER_OFFLINE_TEXT)).toBeInTheDocument();
      await user.click(within(card()).getByRole('button', { name: /fechar ideia/i }));
      await waitFor(() => expect(screen.queryByText(RUNNER_OFFLINE_TEXT)).not.toBeInTheDocument());
      first.unmount();

      // 2. close fails -> Reenviar (retry) clears immediately while pending
      vi.spyOn(api, 'closeIdea').mockRejectedValueOnce(conflict('runner_offline'));
      const pendingRetry = deferred<Idea>();
      vi.spyOn(api, 'retryIdeaMessage').mockReturnValueOnce(pendingRetry.promise);

      const second = renderPage(
        makeIdea({
          messages: [makeIdeaMessage({ id: 'm1', seq: 1, state: 'failed', body: 'segunda' })],
        }),
      );
      await screen.findByText('falhou');
      await user.click(within(card()).getByRole('button', { name: /fechar ideia/i }));
      expect(await screen.findByText(RUNNER_OFFLINE_TEXT)).toBeInTheDocument();
      await user.click(screen.getByRole('button', { name: /reenviar/i }));
      await waitFor(() => expect(screen.queryByText(RUNNER_OFFLINE_TEXT)).not.toBeInTheDocument());
      second.unmount();

      // 3. close fails -> Tentar novamente (retryTurn) clears immediately while pending
      vi.spyOn(api, 'closeIdea').mockRejectedValueOnce(conflict('runner_offline'));
      const pendingRetryTurn = deferred<Idea>();
      vi.spyOn(api, 'retryIdeaTurn').mockReturnValueOnce(pendingRetryTurn.promise);

      const third = renderPage(
        makeIdea({
          retry_turn_id: 't2',
          messages: [makeIdeaMessage({ id: 'e2', seq: 2, author: 'system', kind: 'error', turn_id: 't2', body: 'boom' })],
        }),
      );
      await screen.findByText('boom');
      await user.click(within(card()).getByRole('button', { name: /fechar ideia/i }));
      expect(await screen.findByText(RUNNER_OFFLINE_TEXT)).toBeInTheDocument();
      await user.click(screen.getByRole('button', { name: /tentar novamente/i }));
      await waitFor(() => expect(screen.queryByText(RUNNER_OFFLINE_TEXT)).not.toBeInTheDocument());
      third.unmount();

      // 4. answer fails -> retrying answer clears immediately while pending
      vi.spyOn(api, 'answerIdeaQuestions')
        .mockRejectedValueOnce(conflict('runner_offline'))
        .mockReturnValueOnce(deferred<Idea>().promise);

      const fourth = renderPage(
        makeIdea({
          messages: [
            makeIdeaMessage({
              id: 'q1',
              seq: 1,
              author: 'agent',
              kind: 'questions',
              body: 'Pergunta:',
              payload: {
                answered: false,
                questions: [
                  {
                    header: 'Formato',
                    question: 'Qual formato?',
                    multiSelect: false,
                    options: [{ label: 'PDF', description: '' }],
                  },
                ],
              },
            }),
          ],
        }),
      );
      await user.click(await screen.findByRole('radio', { name: 'PDF' }));
      await user.click(screen.getByRole('button', { name: /enviar respostas/i }));
      expect(await screen.findByText(RUNNER_OFFLINE_TEXT)).toBeInTheDocument();
      await user.click(screen.getByRole('button', { name: /enviar respostas/i }));
      await waitFor(() => expect(screen.queryByText(RUNNER_OFFLINE_TEXT)).not.toBeInTheDocument());
      fourth.unmount();

      // 5. cancel fails -> retrying cancel clears immediately while pending
      vi.spyOn(api, 'cancelIdeaTurn')
        .mockRejectedValueOnce(conflict('runner_offline'))
        .mockReturnValueOnce(deferred<Idea>().promise);

      const fifth = renderPage(makeIdea({ active_turn: makeIdeaTurn({ id: 't9' }) }));
      await user.click(await screen.findByRole('button', { name: /interromper/i }));
      expect(await screen.findByText(RUNNER_OFFLINE_TEXT)).toBeInTheDocument();
      await user.click(screen.getByRole('button', { name: /interromper/i }));
      await waitFor(() => expect(screen.queryByText(RUNNER_OFFLINE_TEXT)).not.toBeInTheDocument());
      fifth.unmount();

      // 6. close fails -> RestartDialog confirmation clears immediately before restart settles
      vi.spyOn(api, 'closeIdea').mockRejectedValueOnce(conflict('runner_offline'));
      vi.spyOn(api, 'restartPreview').mockResolvedValue({
        message_id: 'a1',
        messages_count: 1,
        draft_discarded: false,
        reopens_product: false,
        ...NOTHING_REVERTED,
      });
      const pendingRestart = deferred<Idea>();
      vi.spyOn(api, 'restartIdea').mockReturnValueOnce(pendingRestart.promise);

      renderPage(
        makeIdea({
          messages: [
            makeIdeaMessage({ id: 'u1', seq: 1, body: 'Quero exportar PDF' }),
            makeIdeaMessage({ id: 'a1', seq: 2, author: 'agent', body: 'Entendido.' }),
          ],
        }),
      );
      await screen.findByText('Entendido.');
      await user.click(within(card()).getByRole('button', { name: /fechar ideia/i }));
      expect(await screen.findByText(RUNNER_OFFLINE_TEXT)).toBeInTheDocument();

      await user.click(screen.getByRole('button', { name: /recomeçar daqui/i }));
      const dialog = await screen.findByRole('dialog');
      await user.click(await within(dialog).findByRole('button', { name: /^recomeçar$/i }));
      await waitFor(() => expect(screen.queryByText(RUNNER_OFFLINE_TEXT)).not.toBeInTheDocument());
      const restarted = makeIdea({ active_turn: makeIdeaTurn() });
      vi.mocked(api.getIdea).mockResolvedValue(restarted);
      pendingRestart.resolve(restarted);
      expect(await screen.findByRole('status', { name: 'Pensando…' })).toBeInTheDocument();
    });

    it('shows "Tentar novamente" on a failed close with retry_turn_id and triggers retryTurn on click', async () => {
      const retryTurn = vi.spyOn(api, 'retryIdeaTurn').mockResolvedValue(makeIdea({ active_turn: makeIdeaTurn({ id: 't-close-2', kind: 'close' }) }));
      renderPage(
        makeIdea({
          retry_turn_id: 't-close',
          messages: [
            makeIdeaMessage({ id: 'u1', seq: 1, body: 'Quero exportar PDF' }),
            makeIdeaMessage({
              id: 'e-close',
              seq: 2,
              author: 'system',
              kind: 'error',
              turn_id: 't-close',
              body: 'Falha ao gerar PRD',
            }),
          ],
        }),
      );

      const alert = await screen.findByRole('alert');
      expect(alert).toHaveTextContent('Falha ao gerar PRD');
      const button = within(alert).getByRole('button', { name: /tentar novamente/i });
      await user.click(button);

      expect(retryTurn).toHaveBeenCalledWith('i1', 't-close');
      expect(await screen.findByRole('status', { name: 'Gerando PRD…' })).toBeInTheDocument();
    });
  });
});

describe('IdeaChatPage title edit', () => {
  const headerOf = (container: HTMLElement) => within(container.querySelector('header')!);

  it('saves the title, updating the header, the browser tab and the list, with the title read as the base', async () => {
    const put = vi.spyOn(api, 'updateIdeaTitle').mockResolvedValue(makeIdea({ title: 'Título novo' }));
    const { client, container } = renderPage(makeIdea({ title: 'Título antigo' }));
    client.setQueryData(queryKeys.ideas('p1'), {});
    await user.click(await screen.findByRole('button', { name: 'Editar título da ideia' }));
    const field = screen.getByRole('textbox', { name: 'Título da ideia' });
    await user.clear(field);
    await user.type(field, 'Título novo{Enter}');
    await waitFor(() => expect(headerOf(container).getByRole('heading', { name: 'Título novo' })).toBeInTheDocument());
    expect(put).toHaveBeenCalledWith('i1', 'Título novo', 'Título antigo');
    expect(document.title).toMatch(/^Título novo · /);
    expect(client.getQueryState(queryKeys.ideas('p1'))?.isInvalidated).toBe(true);
  });

  it('shows the title another session saved, at the top and in the tab, when the update event arrives', async () => {
    const { client, container } = renderPage(makeIdea({ title: 'Título antigo' }));
    await screen.findByRole('heading', { name: 'Título antigo' });
    vi.spyOn(api, 'getIdea').mockResolvedValue(makeIdea({ title: 'Título da outra sessão' }));
    act(() => applyServerEvent(client, 'p1', { type: 'DISCOVER_UPDATED', idea_id: 'i1' }));
    await waitFor(() =>
      expect(headerOf(container).getByRole('heading', { name: 'Título da outra sessão' })).toBeInTheDocument(),
    );
    expect(document.title).toMatch(/^Título da outra sessão · /);
  });

  it('shows formatting, HTML and addresses in the title as plain text, in the header and in the tab', async () => {
    const title = '<b>Exportar</b> **PDF** https://exemplo.com/a';
    const { container } = renderPage(makeIdea({ title }));
    const heading = await screen.findByRole('heading', { level: 1 });
    expect(heading).toHaveTextContent(title);
    expect(heading.querySelector('b, strong, a')).toBeNull();
    expect(container.querySelector('header a[href^="https://exemplo"]')).toBeNull();
    expect(document.title).toMatch(/^<b>Exportar<\/b> \*\*PDF\*\* https:\/\/exemplo.com\/a · /);
  });

  it.each(['closed', 'discarded'] as const)('offers no title edit on a %s idea', async (status) => {
    renderPage(makeIdea({ status }));
    await screen.findByRole('heading', { level: 1 });
    expect(screen.queryByRole('button', { name: 'Editar título da ideia' })).not.toBeInTheDocument();
  });

  describe('turn fallbacks', () => {
    it('anchors a single compact notice per turn_id respecting priority and loads logs lazily', async () => {
      const idea = makeIdea({
        messages: [
          makeIdeaMessage({
            id: 'u-int',
            seq: 1,
            author: 'user',
            kind: 'text',
            state: 'interrupted',
            turn_id: 't-fb',
            body: 'Pergunta',
          }),
          makeIdeaMessage({
            id: 'p-1',
            seq: 2,
            author: 'system',
            kind: 'prd_status',
            turn_id: 't-fb',
            payload: { status: 'failed' },
          }),
          makeIdeaMessage({
            id: 'e-1',
            seq: 3,
            author: 'system',
            kind: 'error',
            turn_id: 't-fb',
            body: 'Erro intermediário',
          }),
          makeIdeaMessage({
            id: 'a-1',
            seq: 4,
            author: 'agent',
            kind: 'text',
            turn_id: 't-fb',
            body: 'Resposta final com fallback',
          }),
        ],
      });
      vi.spyOn(api, 'getIdeaTurnFallbacks').mockResolvedValue([
        {
          turn_id: 't-fb',
          status: 'success',
          reason_code: 'quota_or_rate_limit',
          reason_summary: 'Limite de uso atingido',
          primary_model: 'claude-opus-4-6',
          model: 'claude-haiku-4-5',
          title: 'Haiku',
          primary_error: '429 rate limit',
          primary_logs_available: true,
          primary_logs_truncated: false,
        },
      ]);
      const logsSpy = vi
        .spyOn(api, 'getIdeaTurnFallbackLogs')
        .mockResolvedValue({ logs: 'log da tentativa principal', truncated: false });

      renderPage(idea);

      const notices = await screen.findAllByTestId('compact-fallback-notice');
      expect(notices).toHaveLength(1);
      const agentBubble = screen.getByText('Resposta final com fallback').closest('[data-testid="message-text"]');
      expect(agentBubble).not.toBeNull();
      expect(agentBubble!.compareDocumentPosition(notices[0]!) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
      expect(notices[0]).toHaveTextContent(
        'Modelo principal (claude-opus-4-6) falhou (Limite de uso atingido). Executado com fallback para Haiku.',
      );
      expect(logsSpy).not.toHaveBeenCalled();

      await user.click(within(notices[0]!).getByRole('button', { name: /tentativa principal/i }));
      expect(await screen.findByTestId('fallback-primary-logs')).toHaveTextContent('log da tentativa principal');
      expect(logsSpy).toHaveBeenCalledWith(idea.id, 't-fb');
    });

    it('invalidates and refetches turn fallbacks when DISCOVER_UPDATED arrives', async () => {
      const idea = makeIdea({
        messages: [
          makeIdeaMessage({ id: 'a-1', seq: 1, author: 'agent', kind: 'text', turn_id: 't-1', body: 'Oi' }),
        ],
      });
      const fbSpy = vi.spyOn(api, 'getIdeaTurnFallbacks').mockResolvedValue([]);
      const { client } = renderPage(idea);

      await screen.findByText('Oi');
      expect(screen.queryByTestId('compact-fallback-notice')).not.toBeInTheDocument();

      fbSpy.mockResolvedValue([
        {
          turn_id: 't-1',
          status: 'success',
          reason_code: 'provider_or_model_unavailable',
          reason_summary: 'Timeout do provedor',
          primary_model: 'claude-opus-4-6',
          title: 'Sonnet',
          primary_logs_available: false,
          primary_logs_truncated: false,
        },
      ]);
      act(() => applyServerEvent(client, 'p1', { type: 'DISCOVER_UPDATED', idea_id: idea.id }));
      expect(await screen.findByTestId('compact-fallback-notice')).toHaveTextContent('Timeout do provedor');
    });
  });
});

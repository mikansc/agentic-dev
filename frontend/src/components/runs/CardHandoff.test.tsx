import { act, screen, within } from '@testing-library/react';
import { AxiosError, AxiosHeaders } from 'axios';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { applyServerEvent, queryKeys } from '../../hooks/useWebSocket';
import { api } from '../../services/api';
import { makeCard, makeHandoffRefs } from '../../test/factories';
import { renderWithProviders, setupUser } from '../../test/utils';
import type { CardHandoff as Handoff, CardHandoffAgent, CardHandoffs } from '../../types/api';
import { REPORTED_BY_AGENT } from './HandoffReferences';
import { CardHandoff, EMPTY_NO_HANDOFF, OVER_LIMIT, EMPTY_NO_PRODUCERS, REFS_KEPT, RUNNING_CONFLICT } from './CardHandoff';

let user: ReturnType<typeof setupUser>;

beforeEach(() => {
  user = setupUser();
});

function handoff(overrides: Partial<Handoff> = {}): Handoff {
  return {
    id: 'h2',
    column_key: 'doing',
    column_name: 'Doing',
    version: 2,
    origin: 'human',
    agent_run_id: null,
    seq: 2,
    agent_id: 'a1',
    agent_name: 'Dev v1',
    agent_version: 4,
    edited_by: { id: 'u1', name: 'Ana', github_login: 'ana' },
    created_at: '2026-10-30T14:02:00Z',
    content: { summary: 'Login pronto', decisions: ['JWT'], pending: ['Testes de UI'], risks: [] },
    refs: null,
    ...overrides,
  };
}

function agent(overrides: Partial<CardHandoffAgent> = {}): CardHandoffAgent {
  return {
    key: 'a1',
    agent_id: 'a1',
    agent_name: 'Dev v1',
    column_key: 'doing',
    column_name: 'Doing',
    latest: handoff(),
    editable_extras: [],
    versions: [
      { seq: 2, version: 2, origin: 'human', created_at: '2026-10-30T14:02:00Z', agent_name: 'Dev v1', agent_version: 4 },
      { seq: 1, version: 1, origin: 'agent', created_at: '2026-10-30T13:40:00Z', agent_name: 'Dev v1', agent_version: 4 },
    ],
    ...overrides,
  };
}

function handoffs(overrides: Partial<CardHandoffs> = {}): CardHandoffs {
  return {
    producers: [{ key: 'doing', name: 'Doing', agent_id: 'a1', agent_name: 'Dev' }],
    agents: [agent()],
    ...overrides,
  };
}

function conflict(): AxiosError {
  const config = { headers: new AxiosHeaders() };
  return new AxiosError('Request failed', 'ERR_BAD_REQUEST', config, null, {
    status: 409,
    statusText: '',
    headers: {},
    config,
    data: { detail: 'running', code: 'card_running' },
  });
}

const card = makeCard({ id: 'card-1', column: 'review', status: 'ready_for_review' });

describe('CardHandoff', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it('shows the four sections, "Nenhum" for empty lists, and the JSON view', async () => {
    vi.spyOn(api, 'getCardHandoffs').mockResolvedValue(handoffs());
    renderWithProviders(<CardHandoff card={card} />);
    expect(await screen.findByText('Login pronto')).toBeInTheDocument();
    expect(screen.getByText('JWT')).toBeInTheDocument();
    expect(screen.getByText('Testes de UI')).toBeInTheDocument();
    expect(screen.getByText('Nenhum')).toBeInTheDocument();
    expect(screen.getByText(/v2 · humano · Ana/)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'JSON' }));
    expect(JSON.parse(screen.getByTestId('handoff-json').textContent ?? '')).toEqual(handoff().content);
  });

  it('opens an older version read-only', async () => {
    vi.spyOn(api, 'getCardHandoffs').mockResolvedValue(handoffs());
    const getVersion = vi
      .spyOn(api, 'getCardHandoffVersion')
      .mockResolvedValue(handoff({ id: 'h1', version: 1, origin: 'agent', edited_by: null, content: { summary: 'Primeira', decisions: [], pending: [], risks: [] } }));
    renderWithProviders(<CardHandoff card={card} />);
    await user.click(await screen.findByRole('button', { name: 'Versões (2)' }));
    const list = screen.getByRole('list', { name: 'Versões do handoff' });
    await user.click(within(list).getByRole('button', { name: /v1 · agente/ }));
    expect(getVersion).toHaveBeenCalledWith('card-1', 1);
    expect(await screen.findByText('Primeira')).toBeInTheDocument();
    expect(screen.getByText('Versão antiga (somente leitura).')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Editar/ })).not.toBeInTheDocument();
  });

  it('edits a list item and saves a new version', async () => {
    vi.spyOn(api, 'getCardHandoffs').mockResolvedValue(handoffs());
    const create = vi.spyOn(api, 'createCardHandoff').mockResolvedValue(handoff({ version: 3 }));
    renderWithProviders(<CardHandoff card={card} />);
    await user.click(await screen.findByRole('button', { name: /Editar/ }));
    const item = screen.getByRole('textbox', { name: 'Pendências 1' });
    await user.clear(item);
    await user.type(item, 'Testes E2E');
    await user.click(screen.getByRole('button', { name: 'Salvar' }));
    expect(create).toHaveBeenCalledWith('card-1', { agent_id: 'a1', column_key: 'doing' }, {
      summary: 'Login pronto',
      decisions: ['JWT'],
      pending: ['Testes E2E'],
      risks: [],
    });
  });

  it('refuses a blank summary locally and shows the running conflict', async () => {
    vi.spyOn(api, 'getCardHandoffs').mockResolvedValue(handoffs());
    const create = vi.spyOn(api, 'createCardHandoff').mockRejectedValue(conflict());
    renderWithProviders(<CardHandoff card={card} />);
    await user.click(await screen.findByRole('button', { name: /Editar/ }));
    const summary = screen.getByRole('textbox', { name: 'Resumo' });
    await user.clear(summary);
    await user.click(screen.getByRole('button', { name: 'Salvar' }));
    expect(screen.getByRole('alert')).toHaveTextContent('O resumo não pode ficar vazio.');
    expect(create).not.toHaveBeenCalled();
    await user.type(summary, 'Outro resumo');
    await user.click(screen.getByRole('button', { name: 'Salvar' }));
    expect(await screen.findByText(RUNNING_CONFLICT)).toBeInTheDocument();
  });

  it('hides Editar while the card runs', async () => {
    vi.spyOn(api, 'getCardHandoffs').mockResolvedValue(handoffs());
    renderWithProviders(<CardHandoff card={{ ...card, status: 'running' }} />);
    expect(await screen.findByText('Login pronto')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Editar/ })).not.toBeInTheDocument();
  });

  it('hides Editar and Criar handoff for an archived card', async () => {
    vi.spyOn(api, 'getCardHandoffs').mockResolvedValue(
      handoffs({ producers: [{ key: 'doing', name: 'Doing', agent_id: 'a1' }, { key: 'review', name: 'Review', agent_id: 'a2' }] }),
    );
    renderWithProviders(<CardHandoff card={{ ...card, is_archived: true }} />);
    expect(await screen.findByText('Login pronto')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Editar/ })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Criar handoff/ })).not.toBeInTheDocument();
  });

  it('shows the empty states and creates the first handoff', async () => {
    vi.spyOn(api, 'getCardHandoffs').mockResolvedValue(handoffs({ agents: [] }));
    const create = vi.spyOn(api, 'createCardHandoff').mockResolvedValue(handoff({ version: 1 }));
    renderWithProviders(<CardHandoff card={card} />);
    expect(await screen.findByText(EMPTY_NO_HANDOFF)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /Criar handoff/ }));
    expect(screen.getByRole('combobox', { name: 'Agente do handoff' })).toHaveDisplayValue('Dev · Doing');
    await user.type(screen.getByRole('textbox', { name: 'Resumo' }), 'Feito à mão');
    await user.click(screen.getByRole('button', { name: 'Salvar' }));
    expect(create).toHaveBeenCalledWith('card-1', { agent_id: 'a1', column_key: 'doing' }, { summary: 'Feito à mão', decisions: [], pending: [], risks: [] });
  });

  it('explains when no column produces a handoff', async () => {
    vi.spyOn(api, 'getCardHandoffs').mockResolvedValue({ producers: [], agents: [] });
    renderWithProviders(<CardHandoff card={card} />);
    expect(await screen.findByText(EMPTY_NO_PRODUCERS)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Criar handoff/ })).not.toBeInTheDocument();
  });

  it('refetches on CARD_HANDOFF', async () => {
    const get = vi.spyOn(api, 'getCardHandoffs').mockResolvedValue(handoffs());
    const { client } = renderWithProviders(<CardHandoff card={card} />);
    await screen.findByText('Login pronto');
    expect(get).toHaveBeenCalledTimes(1);
    await act(async () => {
      applyServerEvent(client, 'p1', { type: 'CARD_HANDOFF', card_id: 'card-1', column_key: 'doing', version: 3 });
    });
    expect(get).toHaveBeenCalledTimes(2);
    expect(client.getQueryState(queryKeys.cardHandoffs('card-1'))).toBeDefined();
  });


  describe('by agent, with extras (epic 04edd5a0, D13)', () => {
    const planned = (text = 'Passo 1', max = 20) =>
      vi.spyOn(api, 'getCardHandoffs').mockResolvedValue(
        handoffs({
          agents: [
            agent({
              latest: handoff({ content: { ...handoff().content, extras: { plano: text } } }),
              editable_extras: [{ key: 'plano', max_chars: max, declared: true }],
            }),
            agent({
              key: 'a2',
              agent_id: 'a2',
              agent_name: 'Revisor v1',
              latest: handoff({ id: 'h9', seq: 1, agent_id: 'a2', agent_name: 'Revisor v1', content: { summary: 'Revisado', decisions: [], pending: [], risks: [] } }),
            }),
          ],
        }),
      );

    it('lists the agents with their epoch name and shows the extras, plan included', async () => {
      planned();
      renderWithProviders(<CardHandoff card={card} />);
      expect(await screen.findByText('Passo 1')).toBeInTheDocument();
      expect(screen.getByText('plano')).toBeInTheDocument();
      expect(screen.getAllByText('Dev v1').length).toBeGreaterThan(0);
      const options = within(screen.getByRole('combobox', { name: 'Agente produtor' })).getAllByRole('option');
      expect(options.map((o) => o.textContent)).toEqual(['Dev v1 · Doing', 'Revisor v1 · Doing']);
      await user.selectOptions(screen.getByRole('combobox', { name: 'Agente produtor' }), 'a2');
      expect(await screen.findByText('Revisado')).toBeInTheDocument();
      expect(screen.queryByText('Passo 1')).not.toBeInTheDocument();
    });

    it('edits an extra and sends it with the agent', async () => {
      planned();
      const create = vi.spyOn(api, 'createCardHandoff').mockResolvedValue(handoff({ version: 3 }));
      renderWithProviders(<CardHandoff card={card} />);
      await user.click(await screen.findByRole('button', { name: /Editar/ }));
      expect(screen.getByTestId('counter-plano')).toHaveTextContent('7 / 20');
      const field = screen.getByRole('textbox', { name: 'Extra plano' });
      await user.clear(field);
      await user.type(field, 'Passo 2');
      await user.click(screen.getByRole('button', { name: 'Salvar' }));
      expect(create).toHaveBeenCalledWith(
        'card-1',
        { agent_id: 'a1', column_key: 'doing' },
        { summary: 'Login pronto', decisions: ['JWT'], pending: ['Testes de UI'], risks: [], extras: { plano: 'Passo 2' } },
      );
    });

    it('disables Salvar above the ceiling and enables it back, counting code points', async () => {
      planned('ok', 3);
      const create = vi.spyOn(api, 'createCardHandoff').mockResolvedValue(handoff({ version: 3 }));
      renderWithProviders(<CardHandoff card={card} />);
      await user.click(await screen.findByRole('button', { name: /Editar/ }));
      const field = screen.getByRole('textbox', { name: 'Extra plano' });
      await user.clear(field);
      await user.type(field, '😀😀😀');
      expect(screen.getByTestId('counter-plano')).toHaveTextContent('3 / 3');
      expect(screen.getByRole('button', { name: 'Salvar' })).toBeEnabled();
      await user.type(field, 'x');
      expect(screen.getByTestId('counter-plano')).toHaveTextContent('4 / 3');
      expect(screen.getByRole('button', { name: 'Salvar' })).toBeDisabled();
      expect(screen.getByRole('alert')).toHaveTextContent(OVER_LIMIT);
      await user.type(field, '{Backspace}');
      expect(screen.getByRole('button', { name: 'Salvar' })).toBeEnabled();
      expect(create).not.toHaveBeenCalled();
    });

    it('shows the running conflict from the server for a stopped-looking card', async () => {
      planned();
      vi.spyOn(api, 'createCardHandoff').mockRejectedValue(conflict());
      renderWithProviders(<CardHandoff card={card} />);
      await user.click(await screen.findByRole('button', { name: /Editar/ }));
      await user.click(screen.getByRole('button', { name: 'Salvar' }));
      expect(await screen.findByText(RUNNING_CONFLICT)).toBeInTheDocument();
    });

    it.each(['queued', 'waiting_slot', 'waiting_clone'] as const)('hides Editar while the card is %s', async (status) => {
      planned();
      renderWithProviders(<CardHandoff card={{ ...card, status }} />);
      expect(await screen.findByText('Passo 1')).toBeInTheDocument();
      expect(screen.queryByRole('button', { name: /Editar/ })).not.toBeInTheDocument();
    });

    it('keeps the references out of the edit form (read-only)', async () => {
      planned();
      renderWithProviders(<CardHandoff card={card} />);
      await user.click(await screen.findByRole('button', { name: /Editar/ }));
      expect(screen.queryByRole('textbox', { name: /refer/i })).not.toBeInTheDocument();
    });

    it('shows warnings of the displayed version and hides the notice when absent', async () => {
      vi.spyOn(api, 'getCardHandoffs').mockResolvedValue(
        handoffs({
          agents: [
            agent({
              latest: handoff({
                warnings: [
                  { code: 'handoff_extra_truncated', detail: 'Extras acima do limite do manifesto foram cortados.' },
                  { code: 'handoff_refs_discarded' },
                ],
              }),
            }),
          ],
        }),
      );
      renderWithProviders(<CardHandoff card={card} />);
      const notice = await screen.findByRole('status', { name: 'Avisos da versão' });
      expect(within(notice).getByText('Extras acima do limite do manifesto foram cortados.')).toBeInTheDocument();
      expect(within(notice).getByText('handoff_refs_discarded')).toBeInTheDocument();
    });

    it('does not render the warnings notice when warnings is empty or null', async () => {
      vi.spyOn(api, 'getCardHandoffs').mockResolvedValue(
        handoffs({
          agents: [agent({ latest: handoff({ warnings: null }) })],
        }),
      );
      renderWithProviders(<CardHandoff card={card} />);
      expect(await screen.findByText('Login pronto')).toBeInTheDocument();
      expect(screen.queryByRole('status', { name: 'Avisos da versão' })).not.toBeInTheDocument();
    });
  });

  describe('references', () => {
    const refs = makeHandoffRefs({
      files: [
        { path: 'src/a.ts', access: 'changed', change: 'modified', previous_path: null, note: null },
        { path: 'src/velho.ts', access: 'changed', change: 'deleted', previous_path: null, note: null },
        { path: 'src/novo.ts', access: 'changed', change: 'renamed', previous_path: 'src/antigo.ts', note: null },
        { path: 'docs/guia.md', access: 'read', change: null, previous_path: null, note: 'contrato' },
      ],
      commits: [{ sha: 'abcdef1234567', note: null, url: 'https://github.com/a/b/commit/abcdef1234567' }],
      pr_url: 'https://github.com/a/b/pull/9',
      checks: [
        { name: 'pytest', result: 'passed', note: null },
        { name: 'eslint', result: 'failed', note: null },
        { name: 'e2e', result: 'not_run', note: null },
      ],
    });

    const withRefs = (r: typeof refs | null, extra: Partial<Handoff> = {}) =>
      vi.spyOn(api, 'getCardHandoffs').mockResolvedValue(
        handoffs({ agents: handoffs().agents.map((c) => ({ ...c, latest: handoff({ refs: r, ...extra }) })) }),
      );

    it('is collapsed by default and shows every group when opened', async () => {
      withRefs(refs);
      renderWithProviders(<CardHandoff card={card} />);
      const toggle = await screen.findByRole('button', { name: 'Referências (9)' });
      expect(toggle).toHaveAttribute('aria-expanded', 'false');
      expect(screen.queryByText('src/a.ts')).not.toBeInTheDocument();
      await user.click(toggle);
      expect(toggle).toHaveAttribute('aria-expanded', 'true');
      expect(screen.getByText('Alterados (3)')).toBeInTheDocument();
      expect(screen.getByText('Lidos e relevantes (1)')).toBeInTheDocument();
      expect(screen.getByText('removido')).toBeInTheDocument();
      expect(screen.getByText('renomeado')).toBeInTheDocument();
      expect(screen.getByText('src/antigo.ts')).toBeInTheDocument();
      expect(screen.getByText('contrato')).toBeInTheDocument();
      expect(screen.getByRole('link', { name: 'abcdef1' })).toHaveAttribute('href', 'https://github.com/a/b/commit/abcdef1234567');
      expect(screen.getByRole('link', { name: 'https://github.com/a/b/pull/9' })).toBeInTheDocument();
      expect(screen.getByText(REPORTED_BY_AGENT)).toBeInTheDocument();
      expect(screen.getByText('passou')).toBeInTheDocument();
      expect(screen.getByText('falhou')).toBeInTheDocument();
      expect(screen.getByText('não executado')).toBeInTheDocument();
    });

    it('shows a commit without url as plain sha', async () => {
      withRefs(makeHandoffRefs({ commits: [{ sha: 'abcdef1234567', note: null, url: null }] }));
      renderWithProviders(<CardHandoff card={card} />);
      await user.click(await screen.findByRole('button', { name: 'Referências (1)' }));
      expect(screen.getByText('abcdef1')).toBeInTheDocument();
      expect(screen.queryByRole('link')).not.toBeInTheDocument();
    });

    it('renders 300 files in full', async () => {
      withRefs(makeHandoffRefs({ fileCount: 300 }));
      renderWithProviders(<CardHandoff card={card} />);
      await user.click(await screen.findByRole('button', { name: 'Referências (300)' }));
      expect(screen.getByText('src/modulo/arquivo-0.ts')).toBeInTheDocument();
      expect(screen.getByText('src/modulo/arquivo-299.ts')).toBeInTheDocument();
      expect(screen.getByText('Alterados (150)')).toBeInTheDocument();
      expect(screen.getByText('Lidos e relevantes (150)')).toBeInTheDocument();
    });

    it.each([
      ['null refs', null],
      ['empty refs', makeHandoffRefs()],
    ])('hides the section with %s', async (_name, r) => {
      withRefs(r);
      renderWithProviders(<CardHandoff card={card} />);
      expect(await screen.findByText('Login pronto')).toBeInTheDocument();
      expect(screen.queryByRole('button', { name: /Referências/ })).not.toBeInTheDocument();
      expect(screen.getByText(/v2 · humano · Ana/)).toBeInTheDocument();
    });

    it('warns in the edit form that the references are kept, only when the version has them', async () => {
      withRefs(refs);
      renderWithProviders(<CardHandoff card={card} />);
      await user.click(await screen.findByRole('button', { name: /Editar/ }));
      expect(screen.getByRole('status')).toHaveTextContent(REFS_KEPT);
    });

    it('does not warn when editing a version without references', async () => {
      withRefs(null);
      renderWithProviders(<CardHandoff card={card} />);
      await user.click(await screen.findByRole('button', { name: /Editar/ }));
      expect(screen.getByRole('textbox', { name: 'Resumo' })).toBeInTheDocument();
      expect(screen.queryByText(REFS_KEPT)).not.toBeInTheDocument();
    });

    it('does not warn when creating a handoff from scratch', async () => {
      vi.spyOn(api, 'getCardHandoffs').mockResolvedValue(handoffs({ agents: [] }));
      renderWithProviders(<CardHandoff card={card} />);
      await user.click(await screen.findByRole('button', { name: /Criar handoff/ }));
      expect(screen.getByRole('textbox', { name: 'Resumo' })).toBeInTheDocument();
      expect(screen.queryByText(REFS_KEPT)).not.toBeInTheDocument();
    });

    it('shows content and refs in the JSON view, still collapsed', async () => {
      withRefs(refs);
      renderWithProviders(<CardHandoff card={card} />);
      await user.click(await screen.findByRole('button', { name: 'JSON' }));
      expect(JSON.parse(screen.getByTestId('handoff-json').textContent ?? '')).toEqual({ content: handoff().content, refs });
      expect(screen.getByRole('button', { name: 'Referências (9)' })).toHaveAttribute('aria-expanded', 'false');
    });

    it('stays read-only for an archived card and shows an older version\'s own references', async () => {
      withRefs(null);
      vi.spyOn(api, 'getCardHandoffVersion').mockResolvedValue(
        handoff({ id: 'h1', version: 1, refs: makeHandoffRefs({ pr_url: 'https://github.com/a/b/pull/1' }) }),
      );
      renderWithProviders(<CardHandoff card={{ ...card, is_archived: true }} />);
      await user.click(await screen.findByRole('button', { name: 'Versões (2)' }));
      await user.click(within(screen.getByRole('list', { name: 'Versões do handoff' })).getByRole('button', { name: /v1 · agente/ }));
      const toggle = await screen.findByRole('button', { name: 'Referências (1)' });
      await user.click(toggle);
      expect(screen.getByRole('link', { name: 'https://github.com/a/b/pull/1' })).toBeInTheDocument();
      expect(screen.queryByRole('button', { name: /Editar|Criar handoff/ })).not.toBeInTheDocument();
    });
  });
});

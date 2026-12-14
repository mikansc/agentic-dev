import { act, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { epicLogKey, logStore } from '../../hooks/logStore';
import { api } from '../../services/api';
import { makeBoard, makeCard, makeEpic } from '../../test/factories';
import { renderWithProviders, setupUser } from '../../test/utils';
import type { Epic } from '../../types/api';
import { TasksTab } from './TasksTab';

let user: ReturnType<typeof setupUser>;

beforeEach(() => {
  user = setupUser();
});

beforeEach(() => {
  vi.spyOn(api, 'getEpicProgress').mockResolvedValue({ total: 0, done: 0, by_column: [] });
  vi.spyOn(api, 'listBoards').mockResolvedValue([makeBoard()]);
});

afterEach(() => {
  vi.restoreAllMocks();
  logStore.clear(epicLogKey('e1'));
});

const render = (epic: Epic) => renderWithProviders(<TasksTab epic={epic} />, { route: '/' });

describe('TasksTab preparation (feature 029, US4)', () => {
  it('shows the preparation steps and the live job log', async () => {
    render(makeEpic({ status: 'preparing', job_action: 'prepare', job_state: 'running' }));
    const steps = screen.getAllByRole('listitem');
    expect(steps.map((s) => s.textContent?.trim())).toEqual(['Criando branch e ADRs', 'Gerando cards']);
    expect(steps[0]).toHaveAttribute('aria-current', 'step');
    act(() => logStore.append(epicLogKey('e1'), { stream: 'stdout', chunk: 'git push origin epic/1a2b' }));
    expect(await screen.findByText('git push origin epic/1a2b')).toBeInTheDocument();
  });

  it('moves to the card generation step', () => {
    render(makeEpic({ status: 'preparing', job_action: 'generate_cards', job_state: 'queued' }));
    expect(screen.getByText('Gerando cards').closest('li')).toHaveAttribute('aria-current', 'step');
    expect(screen.getByText('Criando branch e ADRs').closest('li')).toHaveAttribute('data-state', 'done');
    expect(screen.getByText('Aguardando vaga ou o runner de quem aprovou o épico…')).toBeInTheDocument();
  });

  it('explains a preparation waiting for the clone (epic 3a00a718, RF-05)', () => {
    render(makeEpic({ status: 'preparing', job_action: 'prepare', job_state: 'waiting_clone' }));
    expect(screen.getByText('Aguardando o clone do projeto…')).toBeInTheDocument();
    expect(screen.queryByText('Aguardando vaga ou o runner de quem aprovou o épico…')).not.toBeInTheDocument();
  });

  it('shows the ADR update of a re-approval', () => {
    render(makeEpic({ status: 'preparing', job_action: 'update_adrs', job_state: 'running' }));
    expect(screen.getByText('Atualizando ADRs')).toBeInTheDocument();
    expect(screen.queryByText('Gerando cards')).not.toBeInTheDocument();
  });

  it('explains a failed preparation and retries it', async () => {
    const retry = vi
      .spyOn(api, 'retryEpicPreparation')
      .mockResolvedValue(makeEpic({ status: 'preparing', job_action: 'prepare', job_state: 'queued' }));
    render(makeEpic({ status: 'prepare_failed', prepare_error: 'gh: permission denied' }));
    expect(screen.getByText('Falha na preparação')).toBeInTheDocument();
    expect(screen.getByRole('alert')).toHaveTextContent('gh: permission denied');
    await user.click(screen.getByRole('button', { name: /Tentar de novo/ }));
    expect(retry).toHaveBeenCalledWith('p1', 'e1');
  });

  it('offers cards for the changes of a re-approval', async () => {
    const generate = vi.spyOn(api, 'generateEpicCards').mockResolvedValue(makeEpic({ status: 'preparing' }));
    render(makeEpic({ status: 'executing', approved_revision: 3, cards_generated_revision: 2 }));
    await user.click(screen.getByRole('button', { name: /Gerar cards para as mudanças/ }));
    expect(generate).toHaveBeenCalledWith('p1', 'e1');
  });

  it('shows nothing extra once the cards are up to date', () => {
    render(makeEpic({ status: 'executing', approved_revision: 2, cards_generated_revision: 2 }));
    expect(screen.queryByRole('button', { name: /Gerar cards/ })).not.toBeInTheDocument();
    expect(screen.queryByLabelText('Preparação do épico')).not.toBeInTheDocument();
  });
});

describe('TasksTab board resolution and child-only progress (D7)', () => {
  it('resolves the Kanban link in planning from the controller card while showing zero child progress', async () => {
    vi.spyOn(api, 'listBoards').mockResolvedValue([
      makeBoard({ id: 'b1', is_default: true, prefix: 'DEF', name: 'Principal' }),
      makeBoard({ id: 'b2', is_default: false, prefix: 'SPEC', name: 'Specs' }),
    ]);
    vi.spyOn(api, 'getEpicProgress').mockResolvedValue({ total: 0, done: 0, by_column: [] });

    render(
      makeEpic({
        status: 'planning',
        target_board_id: 'b2',
        cards: [makeCard({ id: 'ctrl', type: 'epic', board_id: 'b2', column: 'backlog' })],
      }),
    );

    const link = await screen.findByRole('link', { name: /Abrir no Kanban/ });
    expect(link).toHaveAttribute('href', '/projects/p1/board?board=SPEC&epic=e1');
    expect(
      await screen.findByText('Os cards deste épico aparecem aqui assim que forem criados no Kanban, vinculados ao épico.'),
    ).toBeInTheDocument();
    expect(screen.queryByRole('table', { name: 'Cards por coluna' })).not.toBeInTheDocument();
  });

  it('displays only child progress counts and columns while keeping the controller card board link', async () => {
    vi.spyOn(api, 'listBoards').mockResolvedValue([
      makeBoard({ id: 'b2', is_default: false, prefix: 'SPEC', name: 'Specs' }),
    ]);
    vi.spyOn(api, 'getEpicProgress').mockResolvedValue({
      total: 2,
      done: 1,
      by_column: [{ board_id: 'b2', board_name: 'Specs', column: 'doing', column_name: 'Doing', count: 1 }],
    });

    render(
      makeEpic({
        status: 'executing',
        target_board_id: 'b2',
        cards: [
          makeCard({ id: 'ctrl', type: 'epic', board_id: 'b2', column: 'backlog' }),
          makeCard({ id: 'c1', type: 'task', board_id: 'b2', column: 'doing' }),
        ],
      }),
    );

    expect(await screen.findByRole('progressbar', { name: '1 de 2 cards concluídos' })).toBeInTheDocument();
    expect(screen.getByRole('table', { name: 'Cards por coluna' })).toHaveTextContent('SpecsDoing1');
    expect(screen.getByRole('link', { name: /Abrir no Kanban/ })).toHaveAttribute('href', '/projects/p1/board?board=SPEC&epic=e1');
  });
});

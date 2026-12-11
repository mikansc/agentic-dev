import { act, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { epicLogKey, logStore } from '../../hooks/logStore';
import { api } from '../../services/api';
import { makeBoard, makeEpic, renderWithProviders, setupUser } from '../../test/utils';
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

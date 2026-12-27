import { QueryClient } from '@tanstack/react-query';
import { act, screen, waitFor, within } from '@testing-library/react';
import { useState } from 'react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { applyServerEvent, queryKeys } from '../../hooks/useWebSocket';
import { api } from '../../services/api';
import { renderWithProviders, setupUser } from '../../test/utils';
import type { CloneConfirmation, CloneMachineOption, CloneRequestInfo } from '../../types/api';
import {
  CLONE_BATCH_MODAL_TITLE,
  CLONE_MODAL_TITLE,
  CloneConfirmationModal,
  occupationText,
} from './CloneConfirmationModal';

let user: ReturnType<typeof setupUser>;

beforeEach(() => {
  user = setupUser();
});

function machine(overrides: Partial<CloneMachineOption> = {}): CloneMachineOption {
  return { runner_id: 'r1', runner_name: 'laptop', path: '/code/demo', slot_jobs: 0, max_parallel: 2, ...overrides };
}

function confirmation(overrides: Partial<CloneConfirmation> = {}): CloneConfirmation {
  return {
    request_id: 'req-1',
    project_id: 'p1',
    project_name: 'Demo',
    repo: 'acme/demo',
    machines: [machine()],
    runner_id: 'r1',
    created_at: '2026-11-17T12:00:00Z',
    ...overrides,
  };
}

const request = { id: 'req-1', status: 'pending' } as CloneRequestInfo;

function Harness() {
  const [dismissed, setDismissed] = useState<string | null>(null);
  return (
    <>
      <CloneConfirmationModal projectId="p1" dismissed={dismissed} onDismiss={setDismissed} />
      <button type="button" onClick={() => setDismissed(null)}>
        reabrir
      </button>
    </>
  );
}

function renderModal(pending: CloneConfirmation | null) {
  vi.spyOn(api, 'getPendingClone').mockResolvedValue(pending);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  renderWithProviders(<Harness />, client);
  return client;
}

describe('CloneConfirmationModal (epic 3a00a718, D9, D12)', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it('only confirms with a single machine, showing where the clone goes (RF-07)', async () => {
    const confirm = vi.spyOn(api, 'confirmClone').mockResolvedValue(request);
    renderModal(confirmation());
    const dialog = await screen.findByRole('dialog', { name: CLONE_MODAL_TITLE });
    expect(dialog).toHaveTextContent('acme/demo');
    expect(within(dialog).getByTestId('clone-single-machine')).toHaveTextContent('laptop, em /code/demo');
    expect(within(dialog).queryByRole('radio')).not.toBeInTheDocument();
    await user.click(within(dialog).getByRole('button', { name: 'Clonar' }));
    expect(confirm).toHaveBeenCalledWith('p1', 'req-1', 'r1');
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
  });

  it('lists the machines with the least busy pre-selected and clones on the chosen one (RF-06)', async () => {
    const confirm = vi.spyOn(api, 'confirmClone').mockResolvedValue(request);
    renderModal(
      confirmation({
        machines: [
          machine({ runner_id: 'r1', runner_name: 'busy', slot_jobs: 2, max_parallel: 2 }),
          machine({ runner_id: 'r2', runner_name: 'idle', path: '/srv/demo' }),
        ],
        runner_id: 'r2',
      }),
    );
    const dialog = await screen.findByRole('dialog', { name: CLONE_MODAL_TITLE });
    const busy = within(dialog).getByRole('button', { name: /busy/ });
    const idle = within(dialog).getByRole('button', { name: /idle/ });
    expect(idle).toHaveAttribute('aria-pressed', 'true');
    expect(busy).toHaveAttribute('aria-pressed', 'false');
    expect(dialog).toHaveTextContent('2 de 2 vagas ocupadas');
    expect(dialog).toHaveTextContent('/srv/demo');
    await user.click(busy);
    await user.click(within(dialog).getByRole('button', { name: 'Clonar' }));
    expect(confirm).toHaveBeenCalledWith('p1', 'req-1', 'r1');
  });

  it('refuses the clone (RF-08)', async () => {
    const refuse = vi.spyOn(api, 'refuseClone').mockResolvedValue({ ...request, status: 'refused' });
    const confirm = vi.spyOn(api, 'confirmClone');
    renderModal(confirmation());
    await user.click(await screen.findByRole('button', { name: 'Recusar' }));
    expect(refuse).toHaveBeenCalledWith('p1', 'req-1');
    expect(confirm).not.toHaveBeenCalled();
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
  });

  it('shows the error of a confirmation the backend refused', async () => {
    vi.spyOn(api, 'confirmClone').mockRejectedValue(new Error('A máquina está offline'));
    renderModal(confirmation());
    await user.click(await screen.findByRole('button', { name: 'Clonar' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('A máquina está offline');
    expect(screen.getByRole('dialog')).toBeInTheDocument();
  });

  it('opens and closes with CLONE_REQUEST_STATE, as in every tab of the user (D9)', async () => {
    const client = renderModal(null);
    await waitFor(() => expect(api.getPendingClone).toHaveBeenCalledWith('p1'));
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();

    act(() =>
      applyServerEvent(client, 'other-project', {
        type: 'CLONE_REQUEST_STATE',
        project_id: 'p1',
        request_id: 'req-1',
        status: 'awaiting_confirmation',
        confirmation: confirmation(),
      }),
    );
    expect(await screen.findByRole('dialog', { name: CLONE_MODAL_TITLE })).toBeInTheDocument();

    // Another tab confirmed first: the modal closes here too.
    act(() =>
      applyServerEvent(client, 'p1', {
        type: 'CLONE_REQUEST_STATE',
        project_id: 'p1',
        request_id: 'req-1',
        status: 'pending',
        confirmation: null,
      }),
    );
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(client.getQueryData(queryKeys.pendingClone('p1'))).toBeNull();
  });

  it('closes when the pre-selected machine goes offline before the confirmation (D8, D22)', async () => {
    const client = renderModal(confirmation());
    await screen.findByRole('dialog');
    act(() =>
      applyServerEvent(client, 'p1', {
        type: 'CLONE_REQUEST_STATE',
        project_id: 'p1',
        request_id: 'req-1',
        status: 'cancelled',
        confirmation: null,
      }),
    );
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
  });

  it('ignores the end of another request', async () => {
    const client = renderModal(confirmation());
    await screen.findByRole('dialog');
    act(() =>
      applyServerEvent(client, 'p1', {
        type: 'CLONE_REQUEST_STATE',
        project_id: 'p1',
        request_id: 'req-other',
        status: 'succeeded',
        confirmation: null,
      }),
    );
    expect(screen.getByRole('dialog')).toBeInTheDocument();
  });

  it('closed without an answer, stays closed until reopened', async () => {
    renderModal(confirmation());
    await user.click(await screen.findByRole('button', { name: 'Fechar' }));
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'reabrir' }));
    expect(await screen.findByRole('dialog', { name: CLONE_MODAL_TITLE })).toBeInTheDocument();
  });

  it('describes the occupation of a machine', () => {
    expect(occupationText(machine({ slot_jobs: 1, max_parallel: 3 }))).toBe('1 de 3 vagas ocupadas');
    expect(occupationText(machine({ slot_jobs: 0, max_parallel: 2, missing: 2 }))).toBe(
      '2 repositórios faltantes · 0 de 2 vagas ocupadas',
    );
  });

  it('lists missing repositories and confirms/refuses by batch_id (D14)', async () => {
    const confirm = vi.spyOn(api, 'confirmClone').mockResolvedValue({
      id: 'req-1',
      status: 'pending',
      phase: null,
      percent: null,
      category: null,
      message: null,
      attempt: 1,
      created_at: '2026-12-01T12:00:00Z',
      finished_at: null,
    });
    renderModal(
      confirmation({
        batch_id: 'batch-1',
        repositories: [
          { repository_id: 'repo-1', label: 'backend', repo: 'acme/backend', path: '/code/backend' },
          { repository_id: 'repo-2', label: 'frontend', repo: 'acme/frontend', path: '/code/frontend' },
        ],
        machines: [
          machine({ runner_id: 'r1', runner_name: 'laptop', missing: 1, slot_jobs: 0, max_parallel: 2 }),
          machine({ runner_id: 'r2', runner_name: 'desktop', missing: 2, slot_jobs: 1, max_parallel: 4 }),
        ],
      }),
    );

    const dialog = await screen.findByRole('dialog', { name: CLONE_BATCH_MODAL_TITLE });
    expect(within(dialog).getByText('backend')).toBeInTheDocument();
    expect(within(dialog).getByText('frontend')).toBeInTheDocument();
    expect(within(dialog).getByText('1 repositório faltante · 0 de 2 vagas ocupadas')).toBeInTheDocument();
    expect(within(dialog).getByText('2 repositórios faltantes · 1 de 4 vagas ocupadas')).toBeInTheDocument();

    await user.click(within(dialog).getByRole('button', { name: 'Clonar' }));
    expect(confirm).toHaveBeenCalledWith('p1', 'batch-1', 'r1');
  });
});

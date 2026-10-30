import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { applyColumnIntent, type ColumnIntent } from '../../hooks/useBoardColumnsAutosave';
import { api } from '../../services/api';
import { makeAgent, makeBoardColumns, renderWithProviders } from '../../test/utils';
import type { AgentDetail } from '../../types/api';
import type { StepDraft } from '../settings/StepEditor';
import { ColumnHandoffSettings, HINT_INITIAL, HINT_NO_AGENTS, PR_WRITER_OFFER } from './ColumnHandoffSettings';

const dev = makeAgent({ id: 'dev', name: 'Dev' });
const steps = (...ids: string[]): StepDraft[] => ids.map((agent_id, i) => ({ uid: `u${i}`, agent_id, chain_previous: false }));

function setup(stepsByKey: Record<string, StepDraft[]> = { doing: steps('dev'), review: steps('dev') }) {
  const dispatch = vi.fn<(intent: ColumnIntent) => void>();
  const { columns } = makeBoardColumns();
  renderWithProviders(
    <ColumnHandoffSettings
      projectId="p1"
      columns={columns}
      stepsByKey={stepsByKey}
      pendingKeys={new Set()}
      agents={[dev]}
      dispatch={dispatch}
    />,
  );
  return dispatch;
}

describe('ColumnHandoffSettings', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it('toggles the flags of a column', async () => {
    const dispatch = setup();
    await userEvent.click(screen.getByRole('checkbox', { name: 'Doing: produz handoff' }));
    expect(dispatch).toHaveBeenCalledWith({ kind: 'setHandoff', key: 'doing', produces: true, consumes: false });
  });

  it('disables both flags on the initial column and producing without agents', () => {
    setup({ doing: steps('dev') });
    expect(screen.getByRole('checkbox', { name: 'Backlog: produz handoff' })).toBeDisabled();
    expect(screen.getByRole('checkbox', { name: 'Backlog: consome handoff' })).toBeDisabled();
    expect(screen.getByRole('checkbox', { name: 'Backlog: produz handoff' }).closest('td')).toHaveAttribute('title', HINT_INITIAL);
    const staging = screen.getByRole('checkbox', { name: 'Staging: produz handoff' });
    expect(staging).toBeDisabled();
    expect(staging.closest('td')).toHaveAttribute('title', HINT_NO_AGENTS);
    expect(screen.getByRole('checkbox', { name: 'Staging: consome handoff' })).toBeEnabled();
    expect(screen.getByRole('checkbox', { name: 'Doing: produz handoff' })).toBeEnabled();
  });

  it('offers the PR writer when review starts consuming, and adds it as the first step', async () => {
    const writer = { ...makeAgent({ id: 'pw', name: 'PR writer' }), usages: [] } as AgentDetail;
    const ensure = vi.spyOn(api, 'ensurePrWriterAgent').mockResolvedValue(writer);
    const dispatch = setup();
    await userEvent.click(screen.getByRole('checkbox', { name: 'Review: consome handoff' }));
    expect(screen.getByText(PR_WRITER_OFFER)).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Adicionar' }));
    expect(ensure).toHaveBeenCalledWith('p1');
    await waitFor(() =>
      expect(dispatch).toHaveBeenCalledWith({
        kind: 'setSteps',
        columnKey: 'review',
        steps: [expect.objectContaining({ agent_id: 'pw', chain_previous: false }), steps('dev')[0]],
      }),
    );
    expect(screen.queryByText(PR_WRITER_OFFER)).not.toBeInTheDocument();
  });

  it('"Agora não" closes the offer without calls; other columns never offer', async () => {
    const ensure = vi.spyOn(api, 'ensurePrWriterAgent');
    setup();
    await userEvent.click(screen.getByRole('checkbox', { name: 'Doing: consome handoff' }));
    expect(screen.queryByText(PR_WRITER_OFFER)).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole('checkbox', { name: 'Review: consome handoff' }));
    await userEvent.click(screen.getByRole('button', { name: 'Agora não' }));
    expect(screen.queryByText(PR_WRITER_OFFER)).not.toBeInTheDocument();
    expect(ensure).not.toHaveBeenCalled();
  });

  it('does not offer when the PR writer already runs first', async () => {
    const writer = makeAgent({ id: 'pw', name: 'PR writer' });
    const dispatch = vi.fn();
    const { columns } = makeBoardColumns();
    renderWithProviders(
      <ColumnHandoffSettings
        projectId="p1"
        columns={columns}
        stepsByKey={{ review: steps('pw', 'dev') }}
        pendingKeys={new Set()}
        agents={[dev, writer]}
        dispatch={dispatch}
      />,
    );
    await userEvent.click(screen.getByRole('checkbox', { name: 'Review: consome handoff' }));
    expect(screen.queryByText(PR_WRITER_OFFER)).not.toBeInTheDocument();
  });
});

describe('applyColumnIntent setHandoff', () => {
  it('sets the flags of one column only', () => {
    const { columns } = makeBoardColumns();
    const next = applyColumnIntent(columns, { kind: 'setHandoff', key: 'doing', produces: true, consumes: true });
    expect(next.find((c) => c.key === 'doing')).toMatchObject({ handoff_produces: true, handoff_consumes: true });
    expect(next.filter((c) => c.handoff_produces)).toHaveLength(1);
  });
});

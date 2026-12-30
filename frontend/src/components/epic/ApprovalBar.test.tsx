import { AxiosError, AxiosHeaders } from 'axios';
import { screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { api } from '../../services/api';
import { makeBoard, makeEpic, makeEpicRepository } from '../../test/factories';
import { renderWithProviders, setupUser } from '../../test/utils';
import { ApprovalBar, canDecide } from './ApprovalBar';

let user: ReturnType<typeof setupUser>;

beforeEach(() => {
  user = setupUser();
});

afterEach(() => vi.restoreAllMocks());

const refined = makeEpic({
  technical_conversation_id: 'tc1',
  technical_revision: 2,
  repositories: [makeEpicRepository()],
});

function conflict(code: string) {
  return new AxiosError('conflict', '409', undefined, undefined, {
    status: 409,
    statusText: 'Conflict',
    headers: {},
    config: { headers: new AxiosHeaders() },
    data: { detail: 'O épico técnico mudou; recarregue', code },
  });
}

describe('ApprovalBar (feature 029, US3)', () => {
  it('approves on the chosen board, the default one preselected', async () => {
    vi.spyOn(api, 'listBoards').mockResolvedValue([
      makeBoard(),
      makeBoard({ id: 'b2', prefix: 'SPEC', name: 'Speckit', is_default: false }),
    ]);
    const approve = vi.spyOn(api, 'approveEpic').mockResolvedValue(makeEpic({ status: 'preparing' }));
    const onSent = vi.fn();
    renderWithProviders(<ApprovalBar epic={refined} inReview={[]} onSent={onSent} />);

    await user.click(screen.getByRole('button', { name: 'Aprovar épico' }));
    const select = await screen.findByLabelText('Quadro dos cards');
    await waitFor(() => expect(select).toHaveValue('b1'));
    await user.selectOptions(select, 'b2');
    await user.click(screen.getAllByRole('button', { name: /aprovar épico/i }).at(-1)!);
    expect(approve).toHaveBeenCalledWith('p1', 'e1', 2, 'b2');
    await waitFor(() => expect(onSent).toHaveBeenCalled());
  });

  it('preselects epic.target_board_id in ApproveDialog when already set', async () => {
    vi.spyOn(api, 'listBoards').mockResolvedValue([
      makeBoard(),
      makeBoard({ id: 'b2', prefix: 'SPEC', name: 'Speckit', is_default: false }),
    ]);
    const approve = vi.spyOn(api, 'approveEpic').mockResolvedValue(makeEpic({ status: 'preparing' }));
    const onSent = vi.fn();
    renderWithProviders(<ApprovalBar epic={{ ...refined, target_board_id: 'b2' }} inReview={[]} onSent={onSent} />);

    await user.click(screen.getByRole('button', { name: 'Aprovar épico' }));
    const select = await screen.findByLabelText('Quadro dos cards');
    await waitFor(() => expect(select).toHaveValue('b2'));
    await user.click(screen.getAllByRole('button', { name: /aprovar épico/i }).at(-1)!);
    expect(approve).toHaveBeenCalledWith('p1', 'e1', 2, 'b2');
    await waitFor(() => expect(onSent).toHaveBeenCalled());
  });

  it('sends the decisions marked Revisar', async () => {
    const review = vi.spyOn(api, 'reviewTechnical').mockResolvedValue(refined);
    const onSent = vi.fn();
    const items = [
      { key: 'D1', comment: 'E o refresh?' },
      { key: 'D3', comment: null },
    ];
    renderWithProviders(<ApprovalBar epic={refined} inReview={items} onSent={onSent} />);
    expect(screen.queryByRole('button', { name: 'Aprovar épico' })).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Enviar 2 para revisão' }));
    expect(review).toHaveBeenCalledWith('p1', 'e1', 2, items);
    await waitFor(() => expect(onSent).toHaveBeenCalled());
  });

  it('warns that reviewing an approved epic invalidates the approval', () => {
    const approved = makeEpic({
      ...refined,
      status: 'executing',
      approved_at: '2026-11-02T12:00:00Z',
      approved_by: 'ana',
      approved_revision: 2,
    });
    const { unmount } = renderWithProviders(<ApprovalBar epic={approved} inReview={[]} onSent={() => {}} />);
    expect(screen.getByText(/Aprovado por ana em/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Aprovar épico' })).toBeDisabled();
    expect(screen.queryByText(/invalida a aprovação/)).not.toBeInTheDocument();
    unmount();
    renderWithProviders(<ApprovalBar epic={approved} inReview={[{ key: 'D1' }]} onSent={() => {}} />);
    expect(screen.getByText('Enviar invalida a aprovação; os cards existentes não mudam.')).toBeInTheDocument();
  });

  it('asks to reload when the technical epic changed', async () => {
    vi.spyOn(api, 'reviewTechnical').mockRejectedValue(conflict('technical_changed'));
    const { client } = renderWithProviders(<ApprovalBar epic={refined} inReview={[{ key: 'D1' }]} onSent={() => {}} />);
    client.setQueryData(['epic', 'p1', 'e1'], refined);
    await user.click(screen.getByRole('button', { name: 'Enviar 1 para revisão' }));
    expect(await screen.findByText(/O épico técnico mudou; recarregue/)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /Recarregar/ }));
    // The page's epic query (useEpic) refetches.
    expect(client.getQueryState(['epic', 'p1', 'e1'])?.isInvalidated).toBe(true);
    expect(screen.queryByText(/O épico técnico mudou/)).not.toBeInTheDocument();
  });

  it('decides only with a closed round on a reviewable epic', () => {
    expect(canDecide(refined)).toBe(true);
    expect(canDecide(makeEpic({ technical_revision: 0 }))).toBe(false);
    expect(canDecide(makeEpic({ ...refined, status: 'preparing' }))).toBe(false);
    expect(canDecide(makeEpic({ ...refined, archived_at: '2026-11-02T12:00:00Z' }))).toBe(false);
    expect(
      canDecide(
        makeEpic({
          ...refined,
          open_round: { id: 'r', kind: 'review', seq: 2, scope: [], changed_outside_scope: [], started_at: '', closed_at: null, objective: null, cancelled_at: null },
        }),
      ),
    ).toBe(false);
  });
});

describe('ApprovalBar with the product in review (recomeçar conversas, D6)', () => {
  it('disables the approval and explains why', () => {
    const approve = vi.spyOn(api, 'approveEpic');
    renderWithProviders(<ApprovalBar epic={{ ...refined, product_in_review: true }} inReview={[]} onSent={() => {}} />);
    expect(screen.getByRole('button', { name: 'Aprovar épico' })).toBeDisabled();
    expect(screen.getByRole('status')).toHaveTextContent(/produto do épico está em revisão/i);
    expect(approve).not.toHaveBeenCalled();
  });

  it('disables sending decisions to review', () => {
    renderWithProviders(
      <ApprovalBar epic={{ ...refined, product_in_review: true }} inReview={[{ key: 'D1', comment: null }]} onSent={() => {}} />,
    );
    expect(screen.getByRole('button', { name: 'Enviar 1 para revisão' })).toBeDisabled();
  });
});

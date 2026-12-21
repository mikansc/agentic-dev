import { screen, waitFor } from '@testing-library/react';
import { useState } from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { api } from '../services/api';
import { makeAppSettings, makeBoard, makeBoardColumns, makeEpic, makeEpicSummary, makeMe, makeRunner } from '../test/factories';
import { renderWithProviders, withProject, setupUser } from '../test/utils';
import { BOARD_NOT_FOUND, BoardPage } from './BoardPage';

const router = vi.hoisted(() => ({
  search: '?board=XYZ&epic=e1',
  setSearchParams: vi.fn(),
}));

vi.mock('react-router', async (importOriginal) => {
  const actual = await importOriginal<typeof import('react-router')>();
  return {
    ...actual,
    // The real setSearchParams changes identity with the query string, which would mask the
    // epicId dependency. A stable mock keeps `unknown` true while only the epic changes.
    useSearchParams: () => [new URLSearchParams(router.search), router.setSearchParams] as const,
  };
});

function EpicChangeHarness() {
  const [, bump] = useState(0);
  return (
    <>
      <button
        type="button"
        onClick={() => {
          router.search = '?board=XYZ&epic=e2';
          bump((value) => value + 1);
        }}
      >
        Trocar épico
      </button>
      <BoardPage />
    </>
  );
}

const auth = makeEpicSummary({ id: 'e1', title: 'Autenticação via GitHub', cards_total: 2 });
const billing = makeEpicSummary({ id: 'e2', title: 'Cobrança recorrente', cards_total: 1 });

describe('BoardPage unknown board fallback effect', () => {
  beforeEach(() => {
    router.search = '?board=XYZ&epic=e1';
    router.setSearchParams.mockReset();
    vi.spyOn(api, 'listBoards').mockResolvedValue([makeBoard()]);
    vi.spyOn(api, 'getBoardColumns').mockResolvedValue(makeBoardColumns());
    vi.spyOn(api, 'getBoardPipeline').mockResolvedValue({ columns: {} });
    vi.spyOn(api, 'getBoard').mockResolvedValue([]);
    vi.spyOn(api, 'listEpics').mockResolvedValue([auth, billing]);
    vi.spyOn(api, 'getEpic').mockImplementation(async (_projectId, id) =>
      makeEpic(id === billing.id ? { id: billing.id, title: billing.title } : { id: auth.id, title: auth.title }),
    );
    vi.spyOn(api, 'getMe').mockResolvedValue(makeMe({ id: 'u1' }));
    vi.spyOn(api, 'getMyRunners').mockResolvedValue([makeRunner()]);
    vi.spyOn(api, 'getSettings').mockResolvedValue(makeAppSettings());
    vi.spyOn(api, 'getSlotQueue').mockResolvedValue({ items: [] });
    vi.spyOn(api, 'getPendingClone').mockResolvedValue(null);
  });

  afterEach(() => vi.restoreAllMocks());

  it('rewrites the query when only the epic changes while the board stays unknown', async () => {
    const user = setupUser();
    renderWithProviders(withProject(<EpicChangeHarness />), {
      route: '/projects/p1/board',
      path: '/projects/:projectId/board',
    });

    expect(await screen.findByText(BOARD_NOT_FOUND)).toBeInTheDocument();
    await waitFor(() => expect(router.setSearchParams).toHaveBeenLastCalledWith({ epic: 'e1' }, { replace: true }));

    await user.click(screen.getByRole('button', { name: 'Trocar épico' }));

    await waitFor(() => expect(router.setSearchParams).toHaveBeenLastCalledWith({ epic: 'e2' }, { replace: true }));
    expect(screen.getByText(BOARD_NOT_FOUND)).toBeInTheDocument();
  });
});

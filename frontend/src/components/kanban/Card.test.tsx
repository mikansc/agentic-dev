import { QueryClient } from '@tanstack/react-query';
import { fireEvent, screen } from '@testing-library/react';
import { renderToString } from 'react-dom/server';
import { ThemeProvider, ServerStyleSheet } from 'styled-components';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { queryKeys } from '../../hooks/useWebSocket';
import { api } from '../../services/api';
import { theme } from '../../styles/theme';
import { ProjectContext } from '../layout/ProjectContext';
import { makeBoard, makeBoardColumns, makeCard, makeMe, makeProject , makeProjectRepository} from '../../test/factories';
import { renderWithProviders, setupUser } from '../../test/utils';
import type { CardType } from '../../types/api';
import { Card, CardBox, CardContent } from './Card';
import { shouldActivateTouchDrag } from './dragSensors';

let user: ReturnType<typeof setupUser>;

beforeEach(() => {
  user = setupUser();
  vi.spyOn(api, 'getMe').mockResolvedValue(makeMe());
});

afterEach(() => vi.restoreAllMocks());

function client(): QueryClient {
  return new QueryClient({ defaultOptions: { queries: { retry: false, enabled: false } } });
}

describe('CardBox', () => {
  /** Styles emitted for a card box; jsdom drops the `-webkit-*` declarations from computed styles. */
  function cssOfCardBox(): string {
    const sheet = new ServerStyleSheet();
    try {
      renderToString(sheet.collectStyles(<ThemeProvider theme={theme}><CardBox>cartão</CardBox></ThemeProvider>));
      return sheet.getStyleTags();
    } finally {
      sheet.seal();
    }
  }

  it('blocks text selection, magnifier and the system callout so a long press can lift the card (D3)', () => {
    const css = cssOfCardBox();

    // The unprefixed declaration, not the tail of `-webkit-user-select`.
    expect(css).toMatch(/[{;]user-select:none/);
    expect(css).toContain('-webkit-user-select:none');
    expect(css).toContain('-webkit-touch-callout:none');
  });
});

describe('CardContent', () => {
  it('shows the epic icon with an accessible tooltip instead of the native title', async () => {
    renderWithProviders(<CardContent card={makeCard({ epic_id: 'e1', epic_title: 'Auth' })} />, client());
    const icon = screen.getByLabelText('Épico: Auth');
    expect(icon).not.toHaveAttribute('title');

    fireEvent.focus(icon.parentElement as HTMLElement);

    expect(await screen.findByRole('tooltip')).toHaveTextContent('Épico: Auth');
  });

  it('falls back to a generic label without the epic title', () => {
    renderWithProviders(<CardContent card={makeCard({ epic_id: 'e1', epic_title: null })} />, client());
    expect(screen.getByLabelText('Épico')).toBeInTheDocument();
  });

  it('shows no epic icon on standalone cards', () => {
    renderWithProviders(<CardContent card={makeCard({ epic_id: null })} />, client());
    expect(screen.queryByLabelText(/^Épico/)).not.toBeInTheDocument();
  });

  it('shows the readable key of the card above its title (feature 026)', () => {
    renderWithProviders(<CardContent card={makeCard({ key: 'SPEC-7', epic_id: null })} />, client());
    expect(screen.getByText('SPEC-7')).toBeInTheDocument();
  });

  it('places the type chip in the key row, above the title (D8)', () => {
    renderWithProviders(<CardContent card={makeCard({ epic_id: null })} />, client());
    const chip = screen.getByLabelText('Tipo: Tarefa');
    const title = screen.getByRole('heading', { name: 'Setup auth' });
    expect(chip.compareDocumentPosition(title) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it.each<{ type: CardType; label: string }>([
    { type: 'task', label: 'Tarefa' },
    { type: 'epic', label: 'Épico' },
    { type: 'bug', label: 'Bug' },
    { type: 'study', label: 'Estudo' },
  ])('shows the $label chip with its own color and data-type (D8)', ({ type, label }) => {
    renderWithProviders(<CardContent card={makeCard({ type, epic_id: null })} />, client());

    const chip = screen.getByLabelText(`Tipo: ${label}`);
    expect(chip).toHaveTextContent(label);
    expect(chip).toHaveAttribute('data-type', type);
    expect(chip).toHaveStyle({ color: theme.colors.cardType[type].text });
    expect(getComputedStyle(chip).backgroundColor).toBe(theme.colors.cardType[type].background);
    expect(screen.getByRole('note', { name: `Tipo: ${label}` })).toBe(chip);
  });

  it('keeps the type chip distinct from the epic link icon (D8)', () => {
    renderWithProviders(<CardContent card={makeCard({ type: 'epic', epic_id: 'e1', epic_title: 'Auth' })} />, client());

    const chip = screen.getByLabelText('Tipo: Épico');
    const icon = screen.getByRole('img', { name: 'Épico: Auth' });
    expect(chip).not.toBe(icon);
    expect(chip).toHaveAttribute('data-type', 'epic');
    expect(icon.querySelector('svg')).not.toBeNull();
  });

  it('shows the type chip on standalone cards and keeps the epic icon off (D8)', () => {
    renderWithProviders(<CardContent card={makeCard({ epic_id: null, type: 'study' })} />, client());
    expect(screen.getByLabelText('Tipo: Estudo')).toBeInTheDocument();
    expect(screen.queryByLabelText(/^Épico/)).not.toBeInTheDocument();
  });

  it('shows the project-wide queue position of a card waiting for a slot, with an explanation (feature 028)', () => {
    renderWithProviders(<CardContent card={makeCard({ status: 'waiting_slot', epic_id: null })} queuePosition={1} />, client());
    const badge = screen.getByText('Aguardando vaga (posição 1)');
    expect(badge).toHaveAttribute('data-status', 'waiting_slot');
    expect(badge).toHaveAttribute(
      'title',
      'Todas as vagas de execução do runner estão ocupadas. Começa sozinho quando uma vaga liberar.',
    );
  });

  it('shows "Aguardando vaga" without a position while the queue is unknown', () => {
    renderWithProviders(<CardContent card={makeCard({ status: 'waiting_slot', epic_id: null })} />, client());
    expect(screen.getByText('Aguardando vaga')).toBeInTheDocument();
  });

  it('keeps "Aguardando runner" without a position for queued cards', () => {
    renderWithProviders(<CardContent card={makeCard({ status: 'queued', epic_id: null })} queuePosition={2} />, client());
    const badge = screen.getByText('Aguardando runner');
    expect(badge).not.toHaveAttribute('title');
  });

  it('tells the signed-in user\'s queued card from a colleague\'s (D13)', () => {
    const queryClient = client();
    queryClient.setQueryData(queryKeys.me, makeMe({ id: 'me' }));
    renderWithProviders(
      <>
        <CardContent card={makeCard({ id: 'a', status: 'queued', requested_by: { id: 'me', name: 'Eu' } })} />
        <CardContent card={makeCard({ id: 'b', status: 'queued', requested_by: { id: 'u2', name: 'Bruno' } })} />
      </>,
      queryClient,
    );
    expect(screen.getByText('Aguardando seu runner')).toBeInTheDocument();
    expect(screen.getByText('Aguardando runner de Bruno')).toBeInTheDocument();
  });

  it('shows the card pull request and whether it was merged', () => {
    const open = renderWithProviders(
      <CardContent card={makeCard({ pr_url: 'https://github.com/acme/demo/pull/7' })} />,
      client(),
    );
    expect(screen.getByText('PR aberto').closest('[title]')).toHaveAttribute('title', 'https://github.com/acme/demo/pull/7');
    open.unmount();
    renderWithProviders(
      <CardContent card={makeCard({ pr_url: 'https://github.com/acme/demo/pull/7', pr_merged_at: '2026-11-02T10:00:00Z' })} />,
      client(),
    );
    expect(screen.getByText('PR mergeado')).toBeInTheDocument();
  });

  it('shows the merge conflict with the feature branch while the agent resolves it (US5)', () => {
    renderWithProviders(
      <CardContent card={makeCard({ epic_id: 'e1', pr_url: 'https://x/pull/3', merge_conflict_at: '2026-11-03T10:00:00Z' })} />,
      client(),
    );
    expect(screen.getByRole('status')).toHaveTextContent('Conflito com a feature branch: o agente está resolvendo');
    expect(screen.getByText('PR aberto')).toBeInTheDocument();
  });

  it('shows the merged PR without a conflict warning (US5)', () => {
    renderWithProviders(
      <CardContent card={makeCard({ epic_id: 'e1', pr_url: 'https://x/pull/3', pr_merged_at: '2026-11-03T11:00:00Z' })} />,
      client(),
    );
    expect(screen.getByText('PR mergeado')).toBeInTheDocument();
    expect(screen.queryByText(/Conflito com a feature branch/)).not.toBeInTheDocument();
  });

  it('shows no move action on the content rendered in the drag overlay', () => {
    renderWithProviders(<CardContent card={makeCard({ epic_id: null })} />, client());
    expect(screen.queryByRole('button', { name: 'Mover para outro quadro' })).not.toBeInTheDocument();
  });

  it('shows Closes #XXX as an external GitHub issue link when the project uses GitHub (D6)', () => {
    renderWithProviders(
      <ProjectContext.Provider
        value={{ project: makeProject({ repositories: [makeProjectRepository({ repo_url: 'https://github.com/acme/demo.git' })] }), connected: true, openCard: () => {} }}
      >
        <CardContent card={makeCard({ epic_id: null, github_issue_number: 123 })} />
      </ProjectContext.Provider>,
      client(),
    );

    const link = screen.getByRole('link', { name: 'Closes #123' });
    expect(link).toHaveAttribute('href', 'https://github.com/acme/demo/issues/123');
    expect(link).toHaveAttribute('target', '_blank');
    expect(link).toHaveAttribute('rel', 'noopener noreferrer');
  });

  it('shows Closes #XXX as plain text without a link when the project repo is not GitHub (D6)', () => {
    renderWithProviders(
      <ProjectContext.Provider
        value={{ project: makeProject({ repositories: [makeProjectRepository({ repo_url: 'https://gitlab.com/acme/demo.git' })] }), connected: true, openCard: () => {} }}
      >
        <CardContent card={makeCard({ epic_id: null, github_issue_number: 45 })} />
      </ProjectContext.Provider>,
      client(),
    );

    expect(screen.getByText('Closes #45')).toBeInTheDocument();
    expect(screen.queryByRole('link', { name: 'Closes #45' })).not.toBeInTheDocument();
  });

  it('shows no Closes reference when github_issue_number is null', () => {
    renderWithProviders(
      <ProjectContext.Provider
        value={{ project: makeProject({ repositories: [makeProjectRepository({ repo_url: 'https://github.com/acme/demo.git' })] }), connected: true, openCard: () => {} }}
      >
        <CardContent card={makeCard({ epic_id: null, github_issue_number: null })} />
      </ProjectContext.Provider>,
      client(),
    );

    expect(screen.queryByText(/Closes #/)).not.toBeInTheDocument();
  });
});

describe('Card action', () => {
  function mockMoveDialog() {
    vi.spyOn(api, 'listBoards').mockResolvedValue([
      makeBoard({ id: 'b1' }),
      makeBoard({ id: 'b2', prefix: 'SP', name: 'Spec', is_default: false }),
    ]);
    vi.spyOn(api, 'getBoardColumns').mockResolvedValue(makeBoardColumns());
  }

  it('opens the move dialog without opening the card', async () => {
    mockMoveDialog();
    const onOpen = vi.fn();
    renderWithProviders(<Card card={makeCard({ epic_id: null })} onOpen={onOpen} />);

    await user.click(screen.getByRole('button', { name: 'Mover para outro quadro' }));

    expect(onOpen).not.toHaveBeenCalled();
    expect(screen.getByRole('heading', { name: 'Mover para outro quadro' })).toBeInTheDocument();
  });

  it('opens the card with Enter and Space (US-01)', async () => {
    const onOpen = vi.fn();
    renderWithProviders(<Card card={makeCard({ epic_id: null })} onOpen={onOpen} />);
    const card = screen.getByTestId('card-card-1');
    card.focus();

    await user.keyboard('{Enter}');
    expect(onOpen).toHaveBeenCalledTimes(1);

    await user.keyboard(' ');
    expect(onOpen).toHaveBeenCalledTimes(2);
    expect(onOpen).toHaveBeenLastCalledWith(expect.objectContaining({ id: 'card-1' }));
  });

  it('keeps the keyboard activation of "Mover para outro quadro" from opening the card', async () => {
    mockMoveDialog();
    const onOpen = vi.fn();
    renderWithProviders(<Card card={makeCard({ epic_id: null })} onOpen={onOpen} />);
    const move = screen.getByRole('button', { name: 'Mover para outro quadro' });
    move.focus();

    await user.keyboard('{Enter}');

    expect(onOpen).not.toHaveBeenCalled();
    expect(screen.getByRole('heading', { name: 'Mover para outro quadro' })).toBeInTheDocument();
  });

  it('does not open the card, toggle selection, or start drag when interacting with the Closes #XXX link', async () => {
    const onOpen = vi.fn();
    const onToggle = vi.fn();
    const pointerDownSpy = vi.fn();
    renderWithProviders(
      <ProjectContext.Provider
        value={{ project: makeProject({ repositories: [makeProjectRepository({ repo_url: 'https://github.com/acme/demo.git' })] }), connected: true, openCard: () => {} }}
      >
        <div onPointerDown={pointerDownSpy}>
          <Card
            card={makeCard({ epic_id: null, github_issue_number: 77 })}
            onOpen={onOpen}
            selection={{ selected: false, onToggle }}
          />
        </div>
      </ProjectContext.Provider>,
    );

    const link = screen.getByRole('link', { name: 'Closes #77' });

    fireEvent.pointerDown(link);
    expect(pointerDownSpy).not.toHaveBeenCalled();

    await user.click(link);
    expect(onOpen).not.toHaveBeenCalled();
    expect(onToggle).not.toHaveBeenCalled();

    link.focus();
    await user.keyboard('{Enter}');
    await user.keyboard(' ');
    expect(onOpen).not.toHaveBeenCalled();
    expect(onToggle).not.toHaveBeenCalled();
  });

  describe('touch drag (long press)', () => {
    /** A one-finger touchstart on `target`, as the touch sensor's activator reads it. */
    const oneFinger = (target: Element) => ({ touches: { length: 1 } as TouchList, target });

    it('lets a press on the card body start the drag', () => {
      renderWithProviders(<Card card={makeCard({ epic_id: null })} onOpen={vi.fn()} />);

      expect(shouldActivateTouchDrag(oneFinger(screen.getByRole('heading', { name: 'Setup auth' })))).toBe(true);
    });

    it('keeps "Mover para outro quadro" from starting the drag', () => {
      renderWithProviders(<Card card={makeCard({ epic_id: null })} onOpen={vi.fn()} />);
      const move = screen.getByRole('button', { name: 'Mover para outro quadro' });

      expect(shouldActivateTouchDrag(oneFinger(move))).toBe(false);
      expect(shouldActivateTouchDrag(oneFinger(move.querySelector('svg') as Element))).toBe(false);
    });

    it('keeps the selection checkbox from starting the drag', () => {
      renderWithProviders(
        <Card card={makeCard({ epic_id: null })} onOpen={vi.fn()} selection={{ selected: false, onToggle: vi.fn() }} />,
      );

      expect(shouldActivateTouchDrag(oneFinger(screen.getByRole('checkbox', { name: 'Selecionar Setup auth' })))).toBe(
        false,
      );
    });

    it('keeps the Closes #XXX link from starting the drag', () => {
      renderWithProviders(
        <ProjectContext.Provider
          value={{
            project: makeProject({ repositories: [makeProjectRepository({ repo_url: 'https://github.com/acme/demo.git' })] }),
            connected: true,
            openCard: () => {},
          }}
        >
          <Card card={makeCard({ epic_id: null, github_issue_number: 77 })} onOpen={vi.fn()} />
        </ProjectContext.Provider>,
      );

      expect(shouldActivateTouchDrag(oneFinger(screen.getByRole('link', { name: 'Closes #77' })))).toBe(false);
    });
  });

  it('does not render any fallback badge on the kanban card (D8)', () => {
    renderWithProviders(<CardContent card={makeCard({ status: 'failed', epic_id: null })} />, client());
    expect(screen.queryByTestId('fallback-notice')).not.toBeInTheDocument();
    expect(screen.queryByText(/fallback/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/tentativa principal/i)).not.toBeInTheDocument();
  });

  it('shows the repository label on regular cards and hides it on epic controllers', () => {
    const { unmount } = renderWithProviders(
      <CardContent
        card={makeCard({
          type: 'task',
          repository_id: 'r-web',
          repository: { id: 'r-web', label: 'Web', slug: 'acme/web', unlinked: false },
          github_issue_number: 12,
          issue: { number: 12, repository_id: 'r-web', repository_slug: 'acme/web', url: 'https://github.com/acme/web/issues/12' },
        })}
      />,
      client(),
    );
    expect(screen.getByText('Web')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Closes #12' })).toHaveAttribute('href', 'https://github.com/acme/web/issues/12');
    unmount();

    renderWithProviders(
      <CardContent
        card={makeCard({
          type: 'epic',
          repository_id: null,
          repository: null,
          github_issue_number: null,
          issue: null,
        })}
      />,
      client(),
    );
    expect(screen.queryByText('Web')).not.toBeInTheDocument();
    expect(screen.getByText('Épico')).toBeInTheDocument();
  });
});

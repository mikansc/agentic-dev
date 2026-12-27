import { act, screen, waitFor, within } from '@testing-library/react';
import { AxiosError, AxiosHeaders } from 'axios';
import { useState } from 'react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { api } from '../../services/api';
import { makeIdea } from '../../test/factories';
import { renderWithProviders, setupUser } from '../../test/utils';
import type { Idea } from '../../types/api';
import { IdeaAwaitingPanel } from './IdeaAwaitingPanel';
import type { StartBlock } from './ideaState';
import { useIdeaTextEdit } from './useIdeaTextEdit';

let user: ReturnType<typeof setupUser>;
// The harness hands out its setter so a test can play the idea arriving from the server (the WebSocket refetch).
let pushIdea: (next: Idea) => void;

beforeEach(() => {
  vi.restoreAllMocks();
  user = setupUser();
});

const awaiting = (overrides: Partial<Idea> = {}) =>
  makeIdea({
    status: 'awaiting',
    messages: [],
    started_at: null,
    initial_text: 'Quero exportar relatórios',
    title: 'Quero exportar relatórios',
    context_revision: 2,
    ...overrides,
  });

function Harness({
  initial,
  onStart = () => {},
  startBlock = null,
}: {
  initial: Idea;
  onStart?: () => void;
  startBlock?: StartBlock | null;
}) {
  const [idea, setIdea] = useState(initial);
  pushIdea = setIdea;
  const edit = useIdeaTextEdit(idea.id, idea, setIdea);
  return (
    <>
      <IdeaAwaitingPanel idea={idea} edit={edit} onStart={onStart} startBlock={startBlock} />
      <output data-testid="lost-draft">{edit.lostDraft ?? 'none'}</output>
    </>
  );
}

function failure(status: number, code: string) {
  const config = { headers: new AxiosHeaders() };
  return new AxiosError(String(status), 'ERR_BAD_REQUEST', config, null, {
    status,
    statusText: 'Conflict',
    headers: {},
    config,
    data: { detail: 'conflito', code },
  });
}

const box = () => screen.getByRole<HTMLTextAreaElement>('textbox', { name: 'Texto da ideia' });
const saveButton = () => screen.getByRole('button', { name: 'Salvar' });
const shownText = () => screen.getByTestId('idea-initial-text');

async function startEditing() {
  await user.click(screen.getByRole('button', { name: /editar/i }));
}

async function replaceWith(text: string) {
  await user.clear(box());
  await user.click(box());
  await user.paste(text);
}

describe('IdeaAwaitingPanel', () => {
  it('renders the idea text as Markdown, without HTML or loaded images', () => {
    const text = '## Objetivo\n\n- **exportar** PDF\n\n<script>x</script>\n\n![logo](https://exemplo.com/a.png)';
    renderWithProviders(<Harness initial={awaiting({ initial_text: text })} />);

    const box = screen.getByTestId('idea-initial-text');
    expect(within(box).getByRole('heading', { name: 'Objetivo' })).toBeInTheDocument();
    expect(within(box).getByText('exportar').tagName).toBe('STRONG');
    expect(within(box).getAllByRole('listitem')).toHaveLength(1);
    expect(box.querySelector('script')).toBeNull();
    expect(box.querySelector('img')).toBeNull();
    expect(within(box).getByRole('link', { name: 'logo' })).toHaveAttribute('rel', 'noopener noreferrer nofollow');
  });

  it('shows the registered text, the way to edit it and the next step', () => {
    renderWithProviders(<Harness initial={awaiting({ initial_text: 'Linha 1\nLinha 2' })} />);
    expect(shownText()).toHaveTextContent('Linha 1 Linha 2');
    expect(shownText().querySelectorAll('br')).toHaveLength(1);
    expect(screen.getByRole('button', { name: /editar/i })).toBeEnabled();
    expect(screen.getByTestId('awaiting-guidance')).toHaveTextContent(/aguardando refinamento/i);
    expect(screen.getByTestId('awaiting-guidance')).toHaveTextContent(/inicie o refinamento/i);
  });

  it('asks to start the refinement from the highlighted button', async () => {
    const onStart = vi.fn();
    renderWithProviders(<Harness initial={awaiting()} onStart={onStart} />);

    await user.click(screen.getByRole('button', { name: 'Iniciar refinamento' }));

    expect(onStart).toHaveBeenCalledTimes(1);
  });

  it.each([
    ['agent', /Configure um agente em Propriedades/],
    ['editing', /Salve ou cancele a edição/],
  ] as const)('holds the start with the guidance when blocked by %s', async (block, guidance) => {
    const onStart = vi.fn();
    renderWithProviders(<Harness initial={awaiting()} onStart={onStart} startBlock={block} />);

    const start = screen.getByRole('button', { name: 'Iniciar refinamento' });
    expect(start).toBeDisabled();
    expect(start).toHaveAccessibleDescription(guidance);
    await user.click(start);
    expect(onStart).not.toHaveBeenCalled();
  });

  it('has no start button for an idea discarded before it started', () => {
    renderWithProviders(<Harness initial={awaiting({ status: 'discarded' })} />);

    expect(screen.queryByRole('button', { name: 'Iniciar refinamento' })).not.toBeInTheDocument();
  });

  it('offers neither the edit nor the next step for an idea discarded before it started', () => {
    renderWithProviders(<Harness initial={awaiting({ status: 'discarded' })} />);
    expect(shownText()).toHaveTextContent('Quero exportar relatórios');
    expect(screen.queryByRole('button', { name: /editar/i })).not.toBeInTheDocument();
    expect(screen.queryByTestId('awaiting-guidance')).not.toBeInTheDocument();
  });

  it('saves the edit with the revision read when it began and shows the new text', async () => {
    const update = vi
      .spyOn(api, 'updateIdeaText')
      .mockResolvedValue(awaiting({ initial_text: 'Novo texto', title: 'Novo texto', context_revision: 3 }));
    renderWithProviders(<Harness initial={awaiting()} />);
    await startEditing();
    expect(box()).toHaveValue('Quero exportar relatórios');
    await replaceWith('  Novo texto  ');
    await user.click(saveButton());
    expect(update).toHaveBeenCalledWith('i1', 'Novo texto', 2);
    await waitFor(() => expect(shownText()).toHaveTextContent('Novo texto'));
    expect(screen.queryByRole('textbox')).not.toBeInTheDocument();
  });

  it('warns while editing the text that the title no longer follows it, and only then', async () => {
    renderWithProviders(<Harness initial={awaiting()} />);
    expect(screen.queryByTestId('idea-title-detached')).not.toBeInTheDocument();
    await startEditing();
    const notice = screen.getByTestId('idea-title-detached');
    expect(notice).toHaveAttribute('role', 'status');
    expect(notice).toHaveTextContent(
      'O título não acompanha mais o texto. Para mudá-lo, use Editar título no topo da tela.',
    );
    await user.click(screen.getByRole('button', { name: 'Cancelar' }));
    expect(screen.queryByTestId('idea-title-detached')).not.toBeInTheDocument();
  });

  it('cancels keeping the previous text and calling nothing', async () => {
    const update = vi.spyOn(api, 'updateIdeaText');
    renderWithProviders(<Harness initial={awaiting()} />);
    await startEditing();
    await replaceWith('Rascunho descartado');
    await user.click(screen.getByRole('button', { name: 'Cancelar' }));
    expect(shownText()).toHaveTextContent('Quero exportar relatórios');
    expect(update).not.toHaveBeenCalled();
    await startEditing();
    expect(box()).toHaveValue('Quero exportar relatórios');
  });

  it('counts the characters and refuses an empty text or one above 20 mil', async () => {
    const update = vi.spyOn(api, 'updateIdeaText');
    renderWithProviders(<Harness initial={awaiting()} />);
    await startEditing();
    expect(screen.getByTestId('idea-text-counter')).toHaveTextContent('25 / 20.000 caracteres');
    await user.clear(box());
    expect(saveButton()).toBeDisabled();
    await replaceWith('   ');
    expect(saveButton()).toBeDisabled();
    await replaceWith('x'.repeat(20_001));
    expect(screen.getByTestId('idea-text-counter')).toHaveTextContent('20.001 / 20.000 caracteres');
    expect(screen.getByText(/passa de 20\.000 caracteres/i)).toBeInTheDocument();
    expect(saveButton()).toBeDisabled();
    await replaceWith('x'.repeat(20_000));
    expect(saveButton()).toBeEnabled();
    expect(update).not.toHaveBeenCalled();
  });

  it('adopts the new revision without a word when only the revision moved, and sends the text once more', async () => {
    const update = vi
      .spyOn(api, 'updateIdeaText')
      .mockRejectedValueOnce(failure(409, 'idea_changed'))
      .mockResolvedValueOnce(awaiting({ initial_text: 'Meu texto', context_revision: 6 }));
    vi.spyOn(api, 'getIdea').mockResolvedValue(awaiting({ context_revision: 5 }));
    renderWithProviders(<Harness initial={awaiting()} />);
    await startEditing();
    await replaceWith('Meu texto');
    await user.click(saveButton());
    await waitFor(() => expect(shownText()).toHaveTextContent('Meu texto'));
    expect(update.mock.calls).toEqual([
      ['i1', 'Meu texto', 2],
      ['i1', 'Meu texto', 5],
    ]);
    expect(screen.queryByTestId('idea-conflict')).not.toBeInTheDocument();
  });

  it('does not claim the text changed when the revision moves again with the same text after the resend', async () => {
    const update = vi
      .spyOn(api, 'updateIdeaText')
      .mockRejectedValueOnce(failure(409, 'idea_changed'))
      .mockRejectedValueOnce(failure(409, 'idea_changed'))
      .mockResolvedValueOnce(awaiting({ initial_text: 'Meu texto', context_revision: 7 }));
    vi.spyOn(api, 'getIdea')
      .mockResolvedValueOnce(awaiting({ context_revision: 5 }))
      .mockResolvedValueOnce(awaiting({ context_revision: 6 }));
    renderWithProviders(<Harness initial={awaiting()} />);
    await startEditing();
    await replaceWith('Meu texto');
    await user.click(saveButton());
    expect(await screen.findByTestId('idea-moved')).toHaveTextContent(/salve de novo/i);
    expect(screen.queryByTestId('idea-conflict')).not.toBeInTheDocument();
    expect(box()).toHaveValue('Meu texto');
    await user.click(saveButton());
    await waitFor(() => expect(shownText()).toHaveTextContent('Meu texto'));
    expect(update.mock.calls).toEqual([
      ['i1', 'Meu texto', 2],
      ['i1', 'Meu texto', 5],
      ['i1', 'Meu texto', 6],
    ]);
  });

  it('locks the text while the save is pending so nothing typed then is lost', async () => {
    let resolve: (idea: Idea) => void = () => {};
    vi.spyOn(api, 'updateIdeaText').mockReturnValue(new Promise<Idea>((r) => (resolve = r)));
    renderWithProviders(<Harness initial={awaiting()} />);
    await startEditing();
    await replaceWith('Meu texto');
    await user.click(saveButton());
    expect(box()).toHaveAttribute('readonly');
    await user.type(box(), ' digitado depois');
    expect(box()).toHaveValue('Meu texto');
    await act(async () => resolve(awaiting({ initial_text: 'Meu texto', context_revision: 3 })));
    expect(shownText()).toHaveTextContent('Meu texto');
  });

  it('keeps the draft and shows the current text when someone else changed it', async () => {
    const update = vi
      .spyOn(api, 'updateIdeaText')
      .mockRejectedValueOnce(failure(409, 'idea_changed'))
      .mockResolvedValueOnce(awaiting({ initial_text: 'Meu rascunho', context_revision: 4 }));
    vi.spyOn(api, 'getIdea').mockResolvedValue(awaiting({ initial_text: 'Texto da outra pessoa', context_revision: 3 }));
    renderWithProviders(<Harness initial={awaiting()} />);
    await startEditing();
    await replaceWith('Meu rascunho');
    await user.click(saveButton());
    const conflict = await screen.findByTestId('idea-conflict');
    expect(conflict).toHaveTextContent('Texto da outra pessoa');
    expect(box()).toHaveValue('Meu rascunho');
    expect(update).toHaveBeenCalledTimes(1);
    // Saving again is the editor's choice, over the revision they have now seen.
    await user.click(saveButton());
    await waitFor(() => expect(shownText()).toHaveTextContent('Meu rascunho'));
    expect(update).toHaveBeenLastCalledWith('i1', 'Meu rascunho', 3);
  });

  it('turns to read-only and keeps the draft when the save finds the refinement started', async () => {
    vi.spyOn(api, 'updateIdeaText').mockRejectedValue(failure(409, 'idea_already_started'));
    const refetch = vi.spyOn(api, 'getIdea').mockResolvedValue(makeIdea());
    renderWithProviders(<Harness initial={awaiting()} />);
    await startEditing();
    await replaceWith('Meu rascunho');
    await user.click(saveButton());
    await waitFor(() => expect(screen.getByTestId('lost-draft')).toHaveTextContent('Meu rascunho'));
    expect(screen.queryByRole('textbox')).not.toBeInTheDocument();
    expect(refetch).not.toHaveBeenCalled();
  });

  it('turns to read-only and keeps the draft when the idea leaves awaiting during the edit', async () => {
    renderWithProviders(<Harness initial={awaiting()} />);
    await startEditing();
    await replaceWith('Meu rascunho');
    act(() => pushIdea(makeIdea({ status: 'refining', initial_text: 'Quero exportar relatórios' })));
    expect(screen.queryByRole('textbox')).not.toBeInTheDocument();
    expect(screen.getByTestId('lost-draft')).toHaveTextContent('Meu rascunho');
    expect(screen.queryByRole('button', { name: /editar/i })).not.toBeInTheDocument();
  });

  it('keeps editing when the same awaiting idea arrives again as a new object', async () => {
    renderWithProviders(<Harness initial={awaiting()} />);
    await startEditing();
    await replaceWith('Meu rascunho');
    act(() => pushIdea(awaiting({ updated_at: '2026-10-29T10:00:00Z' })));
    expect(box()).toHaveValue('Meu rascunho');
    expect(screen.getByTestId('lost-draft')).toHaveTextContent('none');
  });
});

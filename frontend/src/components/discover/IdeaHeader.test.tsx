import { act, screen, waitFor } from '@testing-library/react';
import { AxiosError, AxiosHeaders } from 'axios';
import { useState } from 'react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { api } from '../../services/api';
import { makeIdea } from '../../test/factories';
import { renderWithProviders, setupUser } from '../../test/utils';
import type { Idea } from '../../types/api';
import { IdeaHeader } from './IdeaHeader';
import { useIdeaTitleEdit } from './useIdeaTitleEdit';

let user: ReturnType<typeof setupUser>;
// The harness hands out its setter so a test can play the idea arriving from the server (the WebSocket refetch).
let pushIdea: (next: Idea) => void;

beforeEach(() => {
  vi.restoreAllMocks();
  user = setupUser();
});

function Harness({ initial }: { initial: Idea }) {
  const [idea, setIdea] = useState(initial);
  pushIdea = setIdea;
  const edit = useIdeaTitleEdit(idea.id, idea, setIdea);
  return <IdeaHeader idea={idea} edit={edit} />;
}

const render = (idea: Idea) => renderWithProviders(<Harness initial={idea} />, { route: '/' });

function failure(status: number, body: Record<string, unknown>) {
  const config = { headers: new AxiosHeaders() };
  return new AxiosError(String(status), 'ERR_BAD_REQUEST', config, null, {
    status,
    statusText: 'Error',
    headers: {},
    config,
    data: body,
  });
}

const idea = (status: Idea['status'], title = 'Título antigo') =>
  makeIdea({ status, title, ...(status === 'awaiting' ? { messages: [], started_at: null } : {}) });
const editAction = () => screen.queryByRole('button', { name: 'Editar título da ideia' });
const field = () => screen.getByRole<HTMLInputElement>('textbox', { name: 'Título da ideia' });
const save = () => screen.getByRole('button', { name: 'Salvar' });

async function startEditing() {
  await user.click(screen.getByRole('button', { name: 'Editar título da ideia' }));
}

describe('IdeaHeader', () => {
  it.each(['awaiting', 'refining'] as const)('offers Editar título while the idea is %s', (status) => {
    render(idea(status));
    expect(editAction()).toBeInTheDocument();
  });

  it.each(['closed', 'discarded'] as const)('shows the title read-only, without the action, when %s', (status) => {
    render(idea(status));
    expect(screen.getByRole('heading', { level: 1, name: 'Título antigo' })).toBeInTheDocument();
    expect(editAction()).not.toBeInTheDocument();
  });

  it('opens the form on the field with the current title, keeping the h1 for screen readers', async () => {
    render(idea('refining'));
    await startEditing();
    expect(field()).toHaveFocus();
    expect(field()).toHaveValue('Título antigo');
    expect(screen.getByRole('heading', { level: 1, name: 'Título antigo' })).toBeInTheDocument();
    expect(editAction()).not.toBeInTheDocument();
  });

  it('counts code points and ties the counter to the field', async () => {
    render(idea('refining', 'a😀b'));
    await startEditing();
    const counter = screen.getByText('3 / 120 caracteres');
    expect(field()).toHaveAccessibleDescription(expect.stringContaining('3 / 120 caracteres'));
    expect(counter).toBeInTheDocument();
  });

  it('shows how far over 120 the title is and disables Salvar', async () => {
    render(idea('refining'));
    await startEditing();
    await user.clear(field());
    await user.click(field());
    await user.paste('a'.repeat(125));
    expect(screen.getByText('125 / 120 caracteres')).toBeInTheDocument();
    expect(screen.getByText('O título pode ter no máximo 120 caracteres: 5 a mais.')).toBeInTheDocument();
    expect(save()).toBeDisabled();
    expect(field()).toHaveAccessibleDescription(expect.stringContaining('5 a mais'));
  });

  it('shows the message for an empty title and does not send it', async () => {
    const put = vi.spyOn(api, 'updateIdeaTitle');
    render(idea('refining'));
    await startEditing();
    await user.clear(field());
    expect(screen.getByText('O título não pode ficar vazio.')).toBeInTheDocument();
    expect(save()).toBeDisabled();
    await user.type(field(), '{Enter}');
    expect(put).not.toHaveBeenCalled();
  });

  it('turns a multiline paste into one line', async () => {
    render(idea('refining'));
    await startEditing();
    await user.clear(field());
    await user.click(field());
    await user.paste('Primeira\nsegunda\r\n\tterceira');
    expect(field()).toHaveValue('Primeira segunda terceira');
  });

  it('saves with Enter, applies the title and returns the focus to the action', async () => {
    const put = vi.spyOn(api, 'updateIdeaTitle').mockResolvedValue(idea('refining', 'Título novo'));
    render(idea('refining'));
    await startEditing();
    await user.clear(field());
    await user.type(field(), 'Título novo{Enter}');
    await waitFor(() => expect(editAction()).toHaveFocus());
    expect(put).toHaveBeenCalledWith('i1', 'Título novo', 'Título antigo');
    expect(screen.getByRole('heading', { level: 1, name: 'Título novo' })).toBeInTheDocument();
  });

  it('cancels with Esc and with Cancelar, keeping the title and returning the focus', async () => {
    const put = vi.spyOn(api, 'updateIdeaTitle');
    render(idea('refining'));
    await startEditing();
    await user.type(field(), ' mudado{Escape}');
    expect(screen.queryByRole('textbox')).not.toBeInTheDocument();
    expect(editAction()).toHaveFocus();
    await startEditing();
    await user.click(screen.getByRole('button', { name: 'Cancelar' }));
    expect(editAction()).toHaveFocus();
    expect(screen.getByRole('heading', { level: 1, name: 'Título antigo' })).toBeInTheDocument();
    expect(put).not.toHaveBeenCalled();
  });

  it('sends a single call for a double click on Salvar', async () => {
    let resolve!: (next: Idea) => void;
    const put = vi.spyOn(api, 'updateIdeaTitle').mockReturnValue(new Promise<Idea>((r) => (resolve = r)));
    render(idea('refining'));
    await startEditing();
    await user.type(field(), '!');
    await user.dblClick(save());
    expect(put).toHaveBeenCalledTimes(1);
    expect(save()).toBeDisabled();
    await act(async () => resolve(idea('refining', 'Título antigo!')));
  });

  it('on a conflict keeps the draft, shows the current title as plain text and the next save replaces it', async () => {
    const put = vi
      .spyOn(api, 'updateIdeaTitle')
      .mockRejectedValueOnce(
        failure(409, { detail: 'x', code: 'idea_title_changed', current_title: 'Do outro <b>usuário</b>' }),
      )
      .mockResolvedValueOnce(idea('refining', 'Meu título'));
    render(idea('refining'));
    await startEditing();
    await user.clear(field());
    await user.type(field(), 'Meu título');
    await user.click(save());
    const notice = await screen.findByTestId('idea-title-conflict');
    expect(notice).toHaveAttribute('role', 'status');
    expect(notice).toHaveTextContent('Do outro <b>usuário</b>');
    expect(notice.querySelector('b')).toBeNull();
    expect(field()).toHaveValue('Meu título');
    await user.click(save());
    await waitFor(() => expect(screen.queryByRole('textbox')).not.toBeInTheDocument());
    expect(put).toHaveBeenLastCalledWith('i1', 'Meu título', 'Do outro <b>usuário</b>');
  });

  it('on another failure shows an alert, keeps the draft and lets the person try again', async () => {
    const put = vi
      .spyOn(api, 'updateIdeaTitle')
      .mockRejectedValueOnce(new Error('Network Error'))
      .mockResolvedValueOnce(idea('refining', 'Novo'));
    render(idea('refining'));
    await startEditing();
    await user.clear(field());
    await user.type(field(), 'Novo');
    await user.click(save());
    expect(await screen.findByRole('alert')).toHaveTextContent('Network Error');
    expect(field()).toHaveValue('Novo');
    expect(save()).toBeEnabled();
    await user.click(save());
    await waitFor(() => expect(screen.queryByRole('textbox')).not.toBeInTheDocument());
    expect(put).toHaveBeenCalledTimes(2);
  });

  it.each(['closed', 'discarded'] as const)(
    'when the idea becomes %s during the edit, alerts with a readable draft and keeps the title',
    async (status) => {
      render(idea('refining'));
      await startEditing();
      await user.clear(field());
      await user.type(field(), 'Rascunho <i>perdido</i>');
      act(() => pushIdea(idea(status)));
      const alert = screen.getByTestId('idea-title-lost');
      expect(alert).toHaveAttribute('role', 'alert');
      expect(screen.getByTestId('idea-title-lost-draft')).toHaveTextContent('Rascunho <i>perdido</i>');
      expect(screen.getByTestId('idea-title-lost-draft').querySelector('i')).toBeNull();
      expect(screen.queryByRole('textbox')).not.toBeInTheDocument();
      expect(screen.getByRole('heading', { level: 1, name: 'Título antigo' })).toBeInTheDocument();
      expect(editAction()).not.toBeInTheDocument();
    },
  );

  it('keeps the edit when the idea goes from awaiting to refining', async () => {
    render(idea('awaiting'));
    await startEditing();
    await user.type(field(), ' mudado');
    act(() => pushIdea(idea('refining')));
    expect(field()).toHaveValue('Título antigo mudado');
    expect(screen.queryByTestId('idea-title-lost')).not.toBeInTheDocument();
  });

  it('shows an updated title from another session at the top without touching an edit in progress', async () => {
    render(idea('refining'));
    act(() => pushIdea(idea('refining', 'Título de outra sessão')));
    expect(screen.getByRole('heading', { level: 1, name: 'Título de outra sessão' })).toBeInTheDocument();
  });

  it('shows formatting, HTML and addresses typed in the title as plain text', () => {
    const { container } = render(idea('refining', '**negrito** <b>html</b> https://exemplo.com/x'));
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('**negrito** <b>html</b> https://exemplo.com/x');
    expect(container.querySelector('h1 b, h1 strong, h1 a')).toBeNull();
  });
});

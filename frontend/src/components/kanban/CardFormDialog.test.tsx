import { QueryClient } from '@tanstack/react-query';
import { screen, waitFor, within } from '@testing-library/react';
import { AxiosError, AxiosHeaders } from 'axios';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { queryKeys } from '../../hooks/useWebSocket';
import { api } from '../../services/api';
import { draftKey, writeDraft } from '../../services/preferences';
import { makeBoard, makeBoardColumns, makeCard, makeEpic, makeEpicSummary, makeProjectRepository, makeTechDecision } from '../../test/factories';
import { renderWithProviders, setupUser } from '../../test/utils';
import type { TaskCard } from '../../types/api';
import { CardFormDialog } from './CardFormDialog';

let user: ReturnType<typeof setupUser>;

beforeEach(() => {
  vi.spyOn(api, 'listProjectRepositories').mockResolvedValue([]);
  vi.spyOn(api, 'listBoards').mockResolvedValue([makeBoard()]);
  vi.spyOn(api, 'getBoardColumns').mockResolvedValue(makeBoardColumns());
  vi.spyOn(api, 'getEpic').mockResolvedValue(makeEpic());
  vi.spyOn(api, 'listEpics').mockResolvedValue([]);
  user = setupUser();
});

afterEach(() => {
  vi.restoreAllMocks();
  localStorage.clear();
});

describe('CardFormDialog (create)', () => {
  it('gives the description a 20-row text area', async () => {
    vi.spyOn(api, 'listEpics').mockResolvedValue([]);
    renderWithProviders(<CardFormDialog projectId="p1" onClose={() => {}} />);

    expect(screen.getByLabelText(/descrição/i)).toHaveAttribute('rows', '20');
  });

  it('starts on the title and skips the disabled save button when cycling with Tab', async () => {
    vi.spyOn(api, 'listEpics').mockResolvedValue([]);
    renderWithProviders(<CardFormDialog projectId="p1" onClose={() => {}} />);

    expect(screen.getByLabelText(/título/i)).toHaveFocus();
    expect(screen.getByRole('button', { name: /salvar/i })).toBeDisabled();
    screen.getByRole('button', { name: 'Cancelar' }).focus();
    await user.tab();
    expect(screen.getByRole('button', { name: 'Fechar' })).toHaveFocus();
  });

  it('requires a non-blank title', async () => {
    vi.spyOn(api, 'listEpics').mockResolvedValue([]);
    renderWithProviders(<CardFormDialog projectId="p1" onClose={() => {}} />);

    const save = screen.getByRole('button', { name: /salvar/i });
    expect(save).toBeDisabled();
    await user.type(screen.getByLabelText(/título/i), '   ');
    expect(save).toBeDisabled();
  });

  it('creates a standalone card with the trimmed title', async () => {
    vi.spyOn(api, 'listEpics').mockResolvedValue([]);
    const create = vi.spyOn(api, 'createProjectCard').mockResolvedValue(makeCard({ epic_id: null }));
    const onClose = vi.fn();
    renderWithProviders(<CardFormDialog projectId="p1" onClose={onClose} />);

    await user.type(screen.getByLabelText(/título/i), '  Fix typo  ');
    await user.type(screen.getByLabelText(/descrição/i), 'README');
    await user.click(screen.getByRole('button', { name: /salvar/i }));

    expect(create).toHaveBeenCalledWith('p1', {
      title: 'Fix typo',
      description: 'README',
      type: 'task',
      epic_id: null,
      github_issue_number: null,
    });
    expect(onClose).toHaveBeenCalled();
  });

  it('starts as Tarefa and offers the four types in pt-BR', async () => {
    vi.spyOn(api, 'listEpics').mockResolvedValue([]);
    renderWithProviders(<CardFormDialog projectId="p1" onClose={() => {}} />);

    const select = screen.getByLabelText(/tipo/i);
    expect(select).toHaveValue('task');
    expect(within(select).getAllByRole('option').map((o) => o.textContent)).toEqual(['Tarefa', 'Épico', 'Bug', 'Estudo']);
  });

  it('creates the card with the chosen type', async () => {
    vi.spyOn(api, 'listEpics').mockResolvedValue([]);
    const create = vi.spyOn(api, 'createProjectCard').mockResolvedValue(makeCard({ type: 'bug', epic_id: null }));
    renderWithProviders(<CardFormDialog projectId="p1" onClose={() => {}} />);

    await user.type(screen.getByLabelText(/título/i), 'Corrigir login');
    await user.selectOptions(screen.getByLabelText(/tipo/i), 'bug');
    await user.click(screen.getByRole('button', { name: /salvar/i }));

    expect(create).toHaveBeenCalledWith('p1', {
      title: 'Corrigir login',
      description: '',
      type: 'bug',
      epic_id: null,
      github_issue_number: null,
    });
  });

  it('restores an in-progress new-card draft when reopened (FR-021)', async () => {
    vi.spyOn(api, 'listEpics').mockResolvedValue([]);
    const first = renderWithProviders(<CardFormDialog projectId="p1" boardId="b1" onClose={() => {}} />);
    await user.type(screen.getByLabelText(/título/i), 'Rascunho');
    first.unmount();
    renderWithProviders(<CardFormDialog projectId="p1" boardId="b1" onClose={() => {}} />);
    expect(screen.getByLabelText(/título/i)).toHaveValue('Rascunho');
  });

  it('keeps the chosen type in the draft and restores it when reopened', async () => {
    vi.spyOn(api, 'listEpics').mockResolvedValue([]);
    const first = renderWithProviders(<CardFormDialog projectId="p1" boardId="b1" onClose={() => {}} />);
    await user.type(screen.getByLabelText(/título/i), 'Rascunho');
    await user.selectOptions(screen.getByLabelText(/tipo/i), 'study');

    const scope = 'card-form:p1:b1';
    expect(JSON.parse(localStorage.getItem(draftKey(scope)) ?? '{}')).toMatchObject({ type: 'study' });
    first.unmount();
    renderWithProviders(<CardFormDialog projectId="p1" boardId="b1" onClose={() => {}} />);
    expect(screen.getByLabelText(/título/i)).toHaveValue('Rascunho');
    expect(screen.getByLabelText(/tipo/i)).toHaveValue('study');
  });

  it('falls back to Tarefa for a draft saved before the type existed', () => {
    vi.spyOn(api, 'listEpics').mockResolvedValue([]);
    writeDraft('card-form:p1:b1', { title: 'Antigo', description: 'Desc', epic_id: '' });
    renderWithProviders(<CardFormDialog projectId="p1" boardId="b1" onClose={() => {}} />);

    expect(screen.getByLabelText(/título/i)).toHaveValue('Antigo');
    expect(screen.getByLabelText(/tipo/i)).toHaveValue('task');
    expect(JSON.parse(localStorage.getItem(draftKey('card-form:p1:b1')) ?? '{}')).toMatchObject({ type: 'task' });
  });

  it('reflects the created card, with its type, in the cached Board', async () => {
    vi.spyOn(api, 'listEpics').mockResolvedValue([]);
    const saved = makeCard({ id: 'new-1', type: 'bug', title: 'Corrigir login', epic_id: null });
    vi.spyOn(api, 'createProjectCard').mockResolvedValue(saved);
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    client.setQueryData(queryKeys.board('p1', 'b1'), []);
    renderWithProviders(<CardFormDialog projectId="p1" boardId="b1" onClose={() => {}} />, { client });

    await user.type(screen.getByLabelText(/título/i), 'Corrigir login');
    await user.selectOptions(screen.getByLabelText(/tipo/i), 'bug');
    await user.click(screen.getByRole('button', { name: /salvar/i }));

    await waitFor(() => expect(client.getQueryData(queryKeys.board('p1', 'b1'))).toEqual([saved]));
    expect(client.getQueryData<TaskCard[]>(queryKeys.board('p1', 'b1'))?.[0]?.type).toBe('bug');
  });

  it('keeps what was typed when the server refuses', async () => {
    vi.spyOn(api, 'listEpics').mockResolvedValue([]);
    vi.spyOn(api, 'createProjectCard').mockRejectedValue(new Error('Epic is archived and read-only'));
    const onClose = vi.fn();
    renderWithProviders(<CardFormDialog projectId="p1" onClose={onClose} />);

    await user.type(screen.getByLabelText(/título/i), 'Fix typo');
    await user.click(screen.getByRole('button', { name: /salvar/i }));

    expect(await screen.findByRole('alert')).toHaveTextContent('Epic is archived and read-only');
    expect(screen.getByLabelText(/título/i)).toHaveValue('Fix typo');
    expect(onClose).not.toHaveBeenCalled();
  });

  it('lists "Nenhum" and the active epics, and links the card to the chosen one', async () => {
    vi.spyOn(api, 'listEpics').mockResolvedValue([makeEpicSummary({ id: 'd1', title: 'Auth' }), makeEpicSummary({ id: 'd2', title: 'Billing' })]);
    const create = vi.spyOn(api, 'createProjectCard').mockResolvedValue(makeCard());
    renderWithProviders(<CardFormDialog projectId="p1" onClose={() => {}} />);

    const select = screen.getByLabelText(/épico/i);
    expect(select).toHaveValue('');
    expect(await screen.findByRole('option', { name: 'Billing' })).toBeInTheDocument();
    expect(within(select).getAllByRole('option').map((o) => o.textContent)).toEqual(['Nenhum', 'Auth', 'Billing']);

    await user.type(screen.getByLabelText(/título/i), 'Fix');
    await user.selectOptions(select, 'd2');
    await user.click(screen.getByRole('button', { name: /salvar/i }));
    expect(create).toHaveBeenCalledWith('p1', {
      title: 'Fix',
      description: '',
      type: 'task',
      epic_id: 'd2',
      github_issue_number: null,
    });
  });

  it.each([
    ['123', 123],
    ['#123', 123],
    ['https://github.com/acme/demo/issues/123', 'https://github.com/acme/demo/issues/123'],
  ])('sends GitHub issue input %s as %s on create', async (rawIssue, expected) => {
    vi.spyOn(api, 'listEpics').mockResolvedValue([]);
    const create = vi.spyOn(api, 'createProjectCard').mockResolvedValue(makeCard({ github_issue_number: 123, epic_id: null }));
    renderWithProviders(<CardFormDialog projectId="p1" onClose={() => {}} />);

    await user.type(screen.getByLabelText(/título/i), 'Com issue');
    await user.type(screen.getByLabelText(/issue do github/i), rawIssue);
    await user.click(screen.getByRole('button', { name: /salvar/i }));

    expect(create).toHaveBeenCalledWith('p1', {
      title: 'Com issue',
      description: '',
      type: 'task',
      epic_id: null,
      github_issue_number: expected,
    });
  });

  it('preserves a GitHub issue URL from another repository so the backend returns 422 issue_repository_mismatch', async () => {
    const apiRepo = makeProjectRepository({ id: 'r-api', label: 'API', repo_slug: 'acme/api', unlinked_at: null });
    vi.spyOn(api, 'listEpics').mockResolvedValue([]);
    vi.spyOn(api, 'listProjectRepositories').mockResolvedValue([apiRepo]);
    vi.spyOn(api, 'listBoards').mockResolvedValue([makeBoard({ id: 'b1', default_repository_id: 'r-api' })]);
    const mismatch = new AxiosError('Unprocessable', 'ERR_BAD_REQUEST', undefined, undefined, {
      status: 422,
      statusText: 'Unprocessable Entity',
      headers: {},
      config: { headers: new AxiosHeaders() },
      data: {
        code: 'issue_repository_mismatch',
        detail: "A issue informada é do repositório 'acme/web', mas o card é do repositório 'API'.",
      },
    });
    const create = vi.spyOn(api, 'createProjectCard').mockRejectedValue(mismatch);
    const onClose = vi.fn();
    renderWithProviders(<CardFormDialog projectId="p1" boardId="b1" onClose={onClose} />);

    const select = await screen.findByLabelText(/repositório/i);
    await waitFor(() => expect(select).toHaveValue('r-api'));
    await user.type(screen.getByLabelText(/título/i), 'Cross-repo issue');
    await user.type(screen.getByLabelText(/issue do github/i), 'https://github.com/acme/web/issues/42');
    await user.click(screen.getByRole('button', { name: /salvar/i }));

    expect(create).toHaveBeenCalledWith('p1', expect.objectContaining({
      repository_id: 'r-api',
      github_issue_number: 'https://github.com/acme/web/issues/42',
    }));
    expect(await screen.findByRole('alert')).toHaveTextContent(/acme\/web/i);
    expect(onClose).not.toHaveBeenCalled();
  });

  it('ignores an unlinked repository saved in a new-card draft and falls back to the board default', async () => {
    const apiRepo = makeProjectRepository({ id: 'r-api', label: 'API', repo_slug: 'acme/api', unlinked_at: null });
    const webRepo = makeProjectRepository({ id: 'r-web', label: 'Web', repo_slug: 'acme/web', unlinked_at: null });
    vi.spyOn(api, 'listEpics').mockResolvedValue([]);
    vi.spyOn(api, 'listProjectRepositories').mockResolvedValue([apiRepo, webRepo]);
    vi.spyOn(api, 'listBoards').mockResolvedValue([makeBoard({ id: 'b1', default_repository_id: 'r-api' })]);
    writeDraft('card-form:p1:b1', {
      title: 'Rascunho',
      description: '',
      epic_id: '',
      type: 'task',
      repository_id: 'r-unlinked',
    });
    const create = vi.spyOn(api, 'createProjectCard').mockResolvedValue(makeCard({ repository_id: 'r-api' }));

    renderWithProviders(<CardFormDialog projectId="p1" boardId="b1" onClose={() => {}} />);
    const select = await screen.findByLabelText(/repositório/i);
    await waitFor(() => expect(select).toHaveValue('r-api'));
    await user.click(screen.getByRole('button', { name: /salvar/i }));

    expect(create).toHaveBeenCalledWith('p1', expect.objectContaining({ repository_id: 'r-api' }));
  });

  it.each(['0', '-1', 'abc'])('shows validation error and disables save for invalid issue %s', async (invalid) => {
    vi.spyOn(api, 'listEpics').mockResolvedValue([]);
    renderWithProviders(<CardFormDialog projectId="p1" onClose={() => {}} />);

    await user.type(screen.getByLabelText(/título/i), 'Card');
    await user.type(screen.getByLabelText(/issue do github/i), invalid);

    expect(screen.getByText(/informe um número positivo/i)).toBeInTheDocument();
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: /salvar/i })).toBeDisabled();
  });

  it('persists github_issue_input in draft, restores it, and removes it when cleared', async () => {
    vi.spyOn(api, 'listEpics').mockResolvedValue([]);
    const scope = 'card-form:p1:b1';
    const first = renderWithProviders(<CardFormDialog projectId="p1" boardId="b1" onClose={() => {}} />);

    await user.type(screen.getByLabelText(/título/i), 'Rascunho');
    await user.type(screen.getByLabelText(/issue do github/i), '#45');
    expect(JSON.parse(localStorage.getItem(draftKey(scope)) ?? '{}')).toMatchObject({ github_issue_input: '#45' });

    first.unmount();
    renderWithProviders(<CardFormDialog projectId="p1" boardId="b1" onClose={() => {}} />);
    const issueField = screen.getByLabelText(/issue do github/i);
    expect(issueField).toHaveValue('#45');

    await user.clear(issueField);
    expect(JSON.parse(localStorage.getItem(draftKey(scope)) ?? '{}')).not.toHaveProperty('github_issue_input');
  });
});

describe('CardFormDialog (edit)', () => {
  it('starts from the card and sends only what changed', async () => {
    vi.spyOn(api, 'listEpics').mockResolvedValue([makeEpicSummary({ id: 'd1', title: 'Auth' })]);
    const update = vi.spyOn(api, 'updateCard').mockResolvedValue(makeCard({ title: 'Renamed' }));
    const onClose = vi.fn();
    renderWithProviders(
      <CardFormDialog projectId="p1" card={makeCard({ title: 'Setup', description: 'Desc', epic_id: 'd1' })} onClose={onClose} />,
    );

    expect(screen.getByRole('heading', { name: 'Editar card' })).toBeInTheDocument();
    expect(screen.getByLabelText(/título/i)).toHaveValue('Setup');
    expect(screen.getByLabelText(/descrição/i)).toHaveValue('Desc');
    await screen.findByRole('option', { name: 'Auth' });
    expect(screen.getByLabelText(/épico/i)).toHaveValue('d1');

    await user.clear(screen.getByLabelText(/título/i));
    await user.type(screen.getByLabelText(/título/i), 'Renamed');
    await user.click(screen.getByRole('button', { name: /salvar/i }));
    expect(update).toHaveBeenCalledWith('card-1', { title: 'Renamed' });
    expect(onClose).toHaveBeenCalled();
  });

  it('unlinks the epic with null', async () => {
    vi.spyOn(api, 'listEpics').mockResolvedValue([makeEpicSummary({ id: 'd1', title: 'Auth' })]);
    const update = vi.spyOn(api, 'updateCard').mockResolvedValue(makeCard({ epic_id: null }));
    renderWithProviders(<CardFormDialog projectId="p1" card={makeCard({ epic_id: 'd1' })} onClose={() => {}} />);

    await screen.findByRole('option', { name: 'Auth' });
    await user.selectOptions(screen.getByLabelText(/épico/i), '');
    await user.click(screen.getByRole('button', { name: /salvar/i }));
    expect(update).toHaveBeenCalledWith('card-1', { epic_id: null });
  });

  it('changes the type together with the other fields in a single PATCH', async () => {
    vi.spyOn(api, 'listEpics').mockResolvedValue([]);
    const update = vi.spyOn(api, 'updateCard').mockResolvedValue(makeCard({ title: 'Renamed', type: 'bug' }));
    const onClose = vi.fn();
    renderWithProviders(
      <CardFormDialog projectId="p1" card={makeCard({ title: 'Setup', description: 'Desc', epic_id: null })} onClose={onClose} />,
    );

    expect(screen.getByLabelText(/tipo/i)).toHaveValue('task');
    await user.clear(screen.getByLabelText(/título/i));
    await user.type(screen.getByLabelText(/título/i), 'Renamed');
    await user.selectOptions(screen.getByLabelText(/tipo/i), 'bug');
    await user.click(screen.getByRole('button', { name: /salvar/i }));

    expect(update).toHaveBeenCalledTimes(1);
    expect(update).toHaveBeenCalledWith('card-1', { title: 'Renamed', type: 'bug' });
    expect(onClose).toHaveBeenCalled();
  });

  it('leaves the type out of the PATCH when it does not change', async () => {
    vi.spyOn(api, 'listEpics').mockResolvedValue([]);
    const update = vi.spyOn(api, 'updateCard').mockResolvedValue(makeCard({ title: 'Renamed', type: 'bug' }));
    renderWithProviders(
      <CardFormDialog projectId="p1" card={makeCard({ title: 'Setup', description: 'Desc', type: 'bug', epic_id: null })} onClose={() => {}} />,
    );

    expect(screen.getByLabelText(/tipo/i)).toHaveValue('bug');
    await user.clear(screen.getByLabelText(/título/i));
    await user.type(screen.getByLabelText(/título/i), 'Renamed');
    await user.click(screen.getByRole('button', { name: /salvar/i }));

    expect(update).toHaveBeenCalledWith('card-1', { title: 'Renamed' });
    expect(update.mock.calls[0]?.[1]).not.toHaveProperty('type');
  });

  it('shows when the card can no longer be edited', async () => {
    vi.spyOn(api, 'listEpics').mockResolvedValue([]);
    vi.spyOn(api, 'updateCard').mockRejectedValue(new Error('Only cards in Backlog can be edited or deleted'));
    renderWithProviders(<CardFormDialog projectId="p1" card={makeCard({ epic_id: null })} onClose={() => {}} />);

    await user.type(screen.getByLabelText(/título/i), '!');
    await user.click(screen.getByRole('button', { name: /salvar/i }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Only cards in Backlog');
  });

  it('displays the 409 detail when creating or editing hits an epic controller conflict', async () => {
    const conflict = new AxiosError('Request failed', 'ERR_BAD_REQUEST', undefined, undefined, {
      status: 409,
      statusText: 'Conflict',
      headers: {},
      config: { headers: new AxiosHeaders() },
      data: { code: 'epic_card_already_exists', detail: 'Epic already has an epic controller card' },
    });
    vi.spyOn(api, 'listEpics').mockResolvedValue([makeEpicSummary({ id: 'd1', title: 'Auth' })]);
    vi.spyOn(api, 'createProjectCard').mockRejectedValue(conflict);
    const onClose = vi.fn();

    const first = renderWithProviders(<CardFormDialog projectId="p1" onClose={onClose} />);
    await user.type(screen.getByLabelText(/título/i), 'Controller');
    await user.selectOptions(screen.getByLabelText(/tipo/i), 'epic');
    await user.selectOptions(screen.getByLabelText(/épico/i), 'd1');
    await user.click(screen.getByRole('button', { name: /salvar/i }));

    expect(await screen.findByRole('alert')).toHaveTextContent('Epic already has an epic controller card');
    expect(onClose).not.toHaveBeenCalled();
    first.unmount();

    vi.spyOn(api, 'updateCard').mockRejectedValue(conflict);
    renderWithProviders(<CardFormDialog projectId="p1" card={makeCard({ epic_id: 'd1' })} onClose={onClose} />);
    await user.selectOptions(screen.getByLabelText(/tipo/i), 'epic');
    await user.click(screen.getByRole('button', { name: /salvar/i }));

    expect(await screen.findByRole('alert')).toHaveTextContent('Epic already has an epic controller card');
    expect(onClose).not.toHaveBeenCalled();
  });

  it('requires selecting a valid epic and hides "Nenhum" when creating an epic card, restoring it for task', async () => {
    vi.spyOn(api, 'listEpics').mockResolvedValue([makeEpicSummary({ id: 'd1', title: 'Auth' })]);
    const create = vi.spyOn(api, 'createProjectCard').mockResolvedValue(makeCard({ type: 'epic', epic_id: 'd1' }));
    renderWithProviders(<CardFormDialog projectId="p1" onClose={() => {}} />);

    await user.type(screen.getByLabelText(/título/i), 'Controlador');
    await user.selectOptions(screen.getByLabelText(/tipo/i), 'epic');

    const epicSelect = screen.getByLabelText(/épico/i);
    expect(within(epicSelect).queryByRole('option', { name: 'Nenhum' })).not.toBeInTheDocument();
    const placeholder = await within(epicSelect).findByRole('option', { name: 'Selecione um épico' });
    expect(placeholder).toBeDisabled();
    expect(screen.getByRole('button', { name: /salvar/i })).toBeDisabled();

    await user.selectOptions(epicSelect, 'd1');
    expect(screen.getByRole('button', { name: /salvar/i })).toBeEnabled();

    await user.selectOptions(screen.getByLabelText(/tipo/i), 'task');
    expect(within(epicSelect).getByRole('option', { name: 'Nenhum' })).toBeInTheDocument();

    await user.selectOptions(screen.getByLabelText(/tipo/i), 'epic');
    await user.click(screen.getByRole('button', { name: /salvar/i }));
    expect(create).toHaveBeenCalledWith('p1', {
      title: 'Controlador',
      description: '',
      type: 'epic',
      epic_id: 'd1',
      github_issue_number: null,
    });
  });

  it('edits an epic card without offering "Nenhum" and saves normally', async () => {
    vi.spyOn(api, 'listEpics').mockResolvedValue([
      makeEpicSummary({ id: 'd1', title: 'Auth' }),
      makeEpicSummary({ id: 'd2', title: 'Billing' }),
    ]);
    const update = vi.spyOn(api, 'updateCard').mockResolvedValue(makeCard({ type: 'epic', epic_id: 'd2', title: 'Novo' }));
    renderWithProviders(
      <CardFormDialog projectId="p1" card={makeCard({ type: 'epic', epic_id: 'd1', title: 'Antigo' })} onClose={() => {}} />,
    );

    const epicSelect = screen.getByLabelText(/épico/i);
    await within(epicSelect).findByRole('option', { name: 'Billing' });
    expect(within(epicSelect).queryByRole('option', { name: 'Nenhum' })).not.toBeInTheDocument();

    await user.clear(screen.getByLabelText(/título/i));
    await user.type(screen.getByLabelText(/título/i), 'Novo');
    await user.selectOptions(epicSelect, 'd2');
    await user.click(screen.getByRole('button', { name: /salvar/i }));
    expect(update).toHaveBeenCalledWith('card-1', { title: 'Novo', epic_id: 'd2' });
  });

  it('blocks saving a legacy epic card without epic_id until a valid epic is chosen', async () => {
    vi.spyOn(api, 'listEpics').mockResolvedValue([makeEpicSummary({ id: 'd1', title: 'Auth' })]);
    const update = vi.spyOn(api, 'updateCard').mockResolvedValue(makeCard({ type: 'epic', epic_id: 'd1' }));
    renderWithProviders(
      <CardFormDialog projectId="p1" card={makeCard({ type: 'epic', epic_id: null, title: 'Legado' })} onClose={() => {}} />,
    );

    const epicSelect = screen.getByLabelText(/épico/i);
    await within(epicSelect).findByRole('option', { name: 'Auth' });
    expect(screen.getByRole('button', { name: /salvar/i })).toBeDisabled();

    await user.selectOptions(epicSelect, 'd1');
    expect(screen.getByRole('button', { name: /salvar/i })).toBeEnabled();
    await user.click(screen.getByRole('button', { name: /salvar/i }));
    expect(update).toHaveBeenCalledWith('card-1', { epic_id: 'd1' });
  });

  it('disables completed epics for epic cards and clears completed selection when switching from task to epic', async () => {
    vi.spyOn(api, 'listEpics').mockResolvedValue([
      makeEpicSummary({ id: 'd1', title: 'Done Epic', status: 'completed' }),
      makeEpicSummary({ id: 'd2', title: 'Active Epic', status: 'executing' }),
    ]);
    renderWithProviders(<CardFormDialog projectId="p1" onClose={() => {}} />);

    await user.type(screen.getByLabelText(/título/i), 'Card');
    const epicSelect = screen.getByLabelText(/épico/i);
    await within(epicSelect).findByRole('option', { name: 'Done Epic' });
    await user.selectOptions(epicSelect, 'd1');
    expect(epicSelect).toHaveValue('d1');

    await user.selectOptions(screen.getByLabelText(/tipo/i), 'epic');
    expect(epicSelect).toHaveValue('');
    expect(within(epicSelect).getByRole('option', { name: 'Done Epic' })).toBeDisabled();
    expect(within(epicSelect).getByRole('option', { name: 'Active Epic' })).toBeEnabled();
    expect(screen.getByRole('button', { name: /salvar/i })).toBeDisabled();

    await user.selectOptions(epicSelect, 'd2');
    expect(screen.getByRole('button', { name: /salvar/i })).toBeEnabled();
  });

  it('pre-fills github_issue_number and omits it from PATCH when unchanged', async () => {
    vi.spyOn(api, 'listEpics').mockResolvedValue([]);
    const update = vi.spyOn(api, 'updateCard').mockResolvedValue(makeCard({ title: 'Renamed', github_issue_number: 88 }));
    renderWithProviders(
      <CardFormDialog projectId="p1" card={makeCard({ title: 'Setup', epic_id: null, github_issue_number: 88 })} onClose={() => {}} />,
    );

    expect(screen.getByLabelText(/issue do github/i)).toHaveValue('88');
    await user.clear(screen.getByLabelText(/título/i));
    await user.type(screen.getByLabelText(/título/i), 'Renamed');
    await user.click(screen.getByRole('button', { name: /salvar/i }));

    expect(update).toHaveBeenCalledWith('card-1', { title: 'Renamed' });
    expect(update.mock.calls[0]?.[1]).not.toHaveProperty('github_issue_number');
  });

  it('sends github_issue_number on edit when changed and sends null when cleared', async () => {
    vi.spyOn(api, 'listEpics').mockResolvedValue([]);
    const update = vi.spyOn(api, 'updateCard').mockResolvedValue(makeCard({ github_issue_number: 42 }));
    const first = renderWithProviders(
      <CardFormDialog projectId="p1" card={makeCard({ epic_id: null, github_issue_number: null })} onClose={() => {}} />,
    );

    await user.type(screen.getByLabelText(/issue do github/i), '#42');
    await user.click(screen.getByRole('button', { name: /salvar/i }));
    expect(update).toHaveBeenCalledWith('card-1', { github_issue_number: 42 });
    first.unmount();

    update.mockClear();
    update.mockResolvedValue(makeCard({ github_issue_number: null }));
    renderWithProviders(
      <CardFormDialog projectId="p1" card={makeCard({ epic_id: null, github_issue_number: 42 })} onClose={() => {}} />,
    );

    await user.clear(screen.getByLabelText(/issue do github/i));
    await user.click(screen.getByRole('button', { name: /salvar/i }));
    expect(update).toHaveBeenCalledWith('card-1', { github_issue_number: null });
  });

  it('pre-selects the board default repository, locks outside Backlog, and clears issue on repository change', async () => {
    const apiRepo = makeProjectRepository({ id: 'r-api', label: 'API', repo_slug: 'acme/api', unlinked_at: null });
    const webRepo = makeProjectRepository({ id: 'r-web', label: 'Web', repo_slug: 'acme/web', unlinked_at: null });
    vi.spyOn(api, 'listProjectRepositories').mockResolvedValue([apiRepo, webRepo]);
    vi.spyOn(api, 'listBoards').mockResolvedValue([makeBoard({ id: 'b1', default_repository_id: 'r-web' })]);
    const create = vi.spyOn(api, 'createProjectCard').mockResolvedValue(makeCard({ repository_id: 'r-web' }));

    const { unmount } = renderWithProviders(<CardFormDialog projectId="p1" boardId="b1" onClose={() => {}} />);
    const select = await screen.findByLabelText(/repositório/i);
    await waitFor(() => expect(select).toHaveValue('r-web'));
    await user.type(screen.getByLabelText(/título/i), 'Novo card');
    await user.click(screen.getByRole('button', { name: /salvar/i }));
    expect(create).toHaveBeenCalledWith('p1', expect.objectContaining({ repository_id: 'r-web' }));
    unmount();

    const update = vi.spyOn(api, 'updateCard').mockResolvedValue(makeCard({ repository_id: 'r-api', github_issue_number: null }));
    renderWithProviders(
      <CardFormDialog
        projectId="p1"
        card={makeCard({ column: 'backlog', repository_id: 'r-web', github_issue_number: 42 })}
        onClose={() => {}}
      />,
    );
    const editSelect = await screen.findByLabelText(/repositório/i);
    await waitFor(() => expect(editSelect).toHaveValue('r-web'));
    await user.selectOptions(editSelect, 'r-api');
    expect(screen.getByRole('status')).toHaveTextContent(/issue vinculada foi limpa/i);
    expect(screen.getByLabelText(/issue do github/i)).toHaveValue('');
    await user.click(screen.getByRole('button', { name: /salvar/i }));
    expect(update).toHaveBeenCalledWith('card-1', { repository_id: 'r-api', github_issue_number: null });
  });

  it('sends github_issue_number when re-entering the same issue number after changing repository', async () => {
    const apiRepo = makeProjectRepository({ id: 'r-api', label: 'API', repo_slug: 'acme/api', unlinked_at: null });
    const webRepo = makeProjectRepository({ id: 'r-web', label: 'Web', repo_slug: 'acme/web', unlinked_at: null });
    vi.spyOn(api, 'listEpics').mockResolvedValue([]);
    vi.spyOn(api, 'listProjectRepositories').mockResolvedValue([apiRepo, webRepo]);
    vi.spyOn(api, 'listBoards').mockResolvedValue([makeBoard({ id: 'b1' })]);
    const update = vi.spyOn(api, 'updateCard').mockResolvedValue(makeCard({ repository_id: 'r-api', github_issue_number: 42 }));

    renderWithProviders(
      <CardFormDialog
        projectId="p1"
        card={makeCard({ column: 'backlog', repository_id: 'r-web', github_issue_number: 42 })}
        onClose={() => {}}
      />,
    );
    const editSelect = await screen.findByLabelText(/repositório/i);
    await waitFor(() => expect(editSelect).toHaveValue('r-web'));
    await user.selectOptions(editSelect, 'r-api');
    await user.type(screen.getByLabelText(/issue do github/i), '#42');
    await user.click(screen.getByRole('button', { name: /salvar/i }));

    expect(update).toHaveBeenCalledWith('card-1', { repository_id: 'r-api', github_issue_number: 42 });
  });

  it('uses card.board_id default repository when editing an epic card on a secondary board without boardId prop', async () => {
    const apiRepo = makeProjectRepository({ id: 'r-api', label: 'API', repo_slug: 'acme/api', unlinked_at: null });
    const webRepo = makeProjectRepository({ id: 'r-web', label: 'Web', repo_slug: 'acme/web', unlinked_at: null });
    vi.spyOn(api, 'listEpics').mockResolvedValue([makeEpicSummary({ id: 'd1', title: 'Auth' })]);
    vi.spyOn(api, 'listProjectRepositories').mockResolvedValue([apiRepo, webRepo]);
    vi.spyOn(api, 'listBoards').mockResolvedValue([
      makeBoard({ id: 'b-default', is_default: true, default_repository_id: 'r-api' }),
      makeBoard({ id: 'b-secondary', is_default: false, default_repository_id: 'r-web' }),
    ]);
    const update = vi.spyOn(api, 'updateCard').mockResolvedValue(makeCard({ type: 'task', repository_id: 'r-web' }));

    renderWithProviders(
      <CardFormDialog
        projectId="p1"
        card={makeCard({ board_id: 'b-secondary', column: 'backlog', type: 'epic', epic_id: 'd1', repository_id: null })}
        onClose={() => {}}
      />,
    );
    await user.selectOptions(screen.getByLabelText(/tipo/i), 'task');
    const select = await screen.findByLabelText(/repositório/i);
    await waitFor(() => expect(select).toHaveValue('r-web'));
    await user.click(screen.getByRole('button', { name: /salvar/i }));

    expect(update).toHaveBeenCalledWith('card-1', { type: 'task', repository_id: 'r-web' });
  });

  it('disables the repository selector when editing a card outside Backlog', async () => {
    const apiRepo = makeProjectRepository({ id: 'r-api', label: 'API', repo_slug: 'acme/api', unlinked_at: null });
    vi.spyOn(api, 'listProjectRepositories').mockResolvedValue([apiRepo]);
    vi.spyOn(api, 'listBoards').mockResolvedValue([makeBoard({ id: 'b1' })]);
    renderWithProviders(
      <CardFormDialog
        projectId="p1"
        card={makeCard({ column: 'doing', repository_id: 'r-api' })}
        onClose={() => {}}
      />,
    );
    expect(await screen.findByLabelText(/repositório/i)).toBeDisabled();
  });

  it('disables the repository selector while board columns are still loading or fail', async () => {
    const apiRepo = makeProjectRepository({ id: 'r-api', label: 'API', repo_slug: 'acme/api', unlinked_at: null });
    vi.spyOn(api, 'listProjectRepositories').mockResolvedValue([apiRepo]);
    vi.spyOn(api, 'listBoards').mockResolvedValue([makeBoard({ id: 'b1' })]);
    vi.spyOn(api, 'getBoardColumns').mockReturnValue(new Promise(() => {}));
    renderWithProviders(
      <CardFormDialog
        projectId="p1"
        card={makeCard({ column: 'backlog', repository_id: 'r-api' })}
        onClose={() => {}}
      />,
    );
    expect(await screen.findByLabelText(/repositório/i)).toBeDisabled();
  });

  it('pre-fills a new card from the shortcut props, in its own draft scope, and reports the save', async () => {
    vi.spyOn(api, 'listEpics').mockResolvedValue([makeEpicSummary({ id: 'e1', title: 'Auth' })]);
    const saved = makeCard({ title: 'T' });
    vi.spyOn(api, 'createProjectCard').mockResolvedValue(saved);
    const onSaved = vi.fn();
    writeDraft('card-form:p1:b1', { title: 'Do Kanban', description: '', epic_id: '', type: 'task' });
    renderWithProviders(
      <CardFormDialog
        projectId="p1"
        boardId="b1"
        initialEpicId="e1"
        initialDescription="Decisão D1"
        draftScope="card-form:p1:b1:decision:e1:D1"
        onSaved={onSaved}
        onClose={() => {}}
      />,
    );
    expect(screen.getByLabelText(/título/i)).toHaveValue('');
    expect(screen.getByLabelText(/descrição/i)).toHaveValue('Decisão D1');
    await waitFor(() => expect(screen.getByLabelText(/épico/i)).toHaveValue('e1'));
    await user.type(screen.getByLabelText(/título/i), 'T');
    await user.click(screen.getByRole('button', { name: 'Salvar' }));
    await waitFor(() => expect(onSaved).toHaveBeenCalledWith(saved));
    expect(localStorage.getItem(draftKey('card-form:p1:b1:decision:e1:D1'))).toBeNull();
    expect(JSON.parse(localStorage.getItem(draftKey('card-form:p1:b1')) ?? '{}')).toMatchObject({ title: 'Do Kanban' });
  });

  it('a saved draft of the shortcut scope wins over the initial values', () => {
    writeDraft('card-form:p1:b1:decision:e1:D1', { title: 'Meio caminho', description: 'Editada', epic_id: 'e1', type: 'task' });
    renderWithProviders(
      <CardFormDialog
        projectId="p1"
        boardId="b1"
        initialEpicId="e1"
        initialDescription="Decisão D1"
        draftScope="card-form:p1:b1:decision:e1:D1"
        onClose={() => {}}
      />,
    );
    expect(screen.getByLabelText(/descrição/i)).toHaveValue('Editada');
  });
});

describe('CardFormDialog (links to decisions and requirements, AD-510)', () => {
  const epicWithRefs = () =>
    makeEpic({
      id: 'd1',
      decisions: [makeTechDecision('D1', 'Usar OAuth'), makeTechDecision('D2', 'Sessão em cookie')],
      requirement_ids: ['RF-01', 'US-05'],
      removed_decision_keys: ['D7'],
    });

  beforeEach(() => {
    vi.spyOn(api, 'listEpics').mockResolvedValue([makeEpicSummary({ id: 'd1', title: 'Auth' }), makeEpicSummary({ id: 'd2', title: 'Billing' })]);
    vi.spyOn(api, 'getEpic').mockImplementation(async (_project, epicId) =>
      epicId === 'd1' ? epicWithRefs() : makeEpic({ id: 'd2', requirement_ids: [] }),
    );
  });

  it('offers no links without an epic and sends the chosen ones on create', async () => {
    const create = vi.spyOn(api, 'createProjectCard').mockResolvedValue(makeCard());
    renderWithProviders(<CardFormDialog projectId="p1" onClose={() => {}} />);

    expect(screen.queryByText(/decisões técnicas \(opcional\)/i)).not.toBeInTheDocument();
    await user.type(screen.getByLabelText(/título/i), 'Login');
    await screen.findByRole('option', { name: 'Auth' });
    await user.selectOptions(screen.getByLabelText(/épico/i), 'd1');
    await user.click(await screen.findByRole('checkbox', { name: 'D2 · Sessão em cookie' }));
    await user.click(screen.getByRole('checkbox', { name: 'US-05' }));
    await user.click(screen.getByRole('button', { name: /salvar/i }));

    expect(create).toHaveBeenCalledWith('p1', {
      title: 'Login',
      description: '',
      type: 'task',
      epic_id: 'd1',
      github_issue_number: null,
      decision_keys: ['D2'],
      requirement_refs: ['US-05'],
    });
  });

  it('lists only the PRD requirements and the active decisions, never the removed one', async () => {
    renderWithProviders(<CardFormDialog projectId="p1" card={makeCard({ epic_id: 'd1' })} onClose={() => {}} />);

    await screen.findByRole('checkbox', { name: 'D1 · Usar OAuth' });
    expect(screen.getAllByRole('checkbox').map((c) => c.closest('label')?.textContent)).toEqual([
      'D1 · Usar OAuth',
      'D2 · Sessão em cookie',
      'RF-01',
      'US-05',
    ]);
  });

  it('explains the empty requirement list and still saves', async () => {
    const create = vi.spyOn(api, 'createProjectCard').mockResolvedValue(makeCard());
    renderWithProviders(<CardFormDialog projectId="p1" onClose={() => {}} />);

    await user.type(screen.getByLabelText(/título/i), 'Sem reqs');
    await screen.findByRole('option', { name: 'Billing' });
    await user.selectOptions(screen.getByLabelText(/épico/i), 'd2');

    expect(await screen.findByText(/nenhum requisito .* foi detectado no PRD/i)).toBeInTheDocument();
    expect(screen.getByText(/ainda não tem decisões técnicas ativas/i)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /salvar/i }));
    expect(create).toHaveBeenCalledWith('p1', {
      title: 'Sem reqs',
      description: '',
      type: 'task',
      epic_id: 'd2',
      github_issue_number: null,
    });
  });

  it('sends only the links that changed on edit, keeping a removed decision as history until unlinked', async () => {
    const update = vi.spyOn(api, 'updateCard').mockResolvedValue(makeCard());
    renderWithProviders(
      <CardFormDialog
        projectId="p1"
        card={makeCard({ epic_id: 'd1', decision_keys: ['D1', 'D7'], requirement_refs: ['RF-01'] })}
        onClose={() => {}}
      />,
    );

    const removed = await screen.findByRole('checkbox', { name: 'D7' });
    expect(removed).toBeChecked();
    expect(screen.getByText('removida')).toBeInTheDocument();
    expect(screen.getByRole('checkbox', { name: 'D1 · Usar OAuth' })).toBeChecked();

    await user.click(removed);
    expect(screen.queryByText('removida')).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /salvar/i }));
    expect(update).toHaveBeenCalledWith('card-1', { decision_keys: ['D1'] });
  });

  it('keeps citations written by the card generator and sends them back untouched', async () => {
    const update = vi.spyOn(api, 'updateCard').mockResolvedValue(makeCard());
    renderWithProviders(
      <CardFormDialog
        projectId="p1"
        card={makeCard({ epic_id: 'd1', requirement_refs: ['O usuário entra com GitHub'] })}
        onClose={() => {}}
      />,
    );

    await screen.findByText(/citações mantidas no card: o usuário entra com github/i);
    await user.click(screen.getByRole('checkbox', { name: 'RF-01' }));
    await user.click(screen.getByRole('button', { name: /salvar/i }));
    expect(update).toHaveBeenCalledWith('card-1', { requirement_refs: ['O usuário entra com GitHub', 'RF-01'] });
  });

  it('warns before saving that switching or removing the epic clears the links', async () => {
    const update = vi.spyOn(api, 'updateCard').mockResolvedValue(makeCard());
    renderWithProviders(
      <CardFormDialog projectId="p1" card={makeCard({ epic_id: 'd1', decision_keys: ['D1'], requirement_refs: ['RF-01'] })} onClose={() => {}} />,
    );
    await screen.findByRole('checkbox', { name: 'D1 · Usar OAuth' });
    const warning = /vínculos do card com decisões técnicas e requisitos do épico anterior serão removidos/i;
    expect(screen.queryByText(warning)).not.toBeInTheDocument();

    await user.selectOptions(screen.getByLabelText(/épico/i), 'd2');
    expect(screen.getByText(warning)).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByRole('checkbox', { name: /D1/ })).not.toBeInTheDocument());

    await user.selectOptions(screen.getByLabelText(/épico/i), '');
    expect(screen.getByText(warning)).toBeInTheDocument();
    expect(screen.queryByText(/requisitos do prd/i)).not.toBeInTheDocument();

    // Back to the card's own epic: nothing is cleared and its links return.
    await user.selectOptions(screen.getByLabelText(/épico/i), 'd1');
    expect(screen.queryByText(warning)).not.toBeInTheDocument();
    expect(await screen.findByRole('checkbox', { name: 'D1 · Usar OAuth' })).toBeChecked();

    await user.selectOptions(screen.getByLabelText(/épico/i), '');
    await user.click(screen.getByRole('button', { name: /salvar/i }));
    // The links leave in the server's hands: only the epic travels.
    expect(update).toHaveBeenCalledWith('card-1', { epic_id: null });
  });
});

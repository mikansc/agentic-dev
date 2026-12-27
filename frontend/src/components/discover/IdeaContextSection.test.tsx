import { QueryClient } from '@tanstack/react-query';
import { act, screen, waitFor, within } from '@testing-library/react';
import { useState } from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { queryKeys } from '../../hooks/useWebSocket';
import { api } from '../../services/api';
import { apiError } from '../../test/errors';
import { makeIdea, makeIdeaContext, makeIdeaFile, makeIdeaFileContent, makeIdeaLink } from '../../test/factories';
import { renderWithProviders, setupUser } from '../../test/utils';
import type { Idea, IdeaFileRejection } from '../../types/api';
import { IdeaContextSection } from './IdeaContextSection';

let user: ReturnType<typeof setupUser>;
// The harness hands out its setter so a test can play the idea arriving from the server (the WebSocket refetch).
let pushIdea: (next: Idea) => void;

beforeEach(() => {
  vi.restoreAllMocks();
  // The picker filters by `accept`; a real one can be switched to "All files", which the pdf case plays.
  user = setupUser({ applyAccept: false });
});

afterEach(() => {
  vi.unstubAllGlobals();
});

const awaiting = (overrides: Partial<Idea> = {}) =>
  makeIdea({ status: 'awaiting', messages: [], started_at: null, ...overrides });

function Harness({ initial }: { initial: Idea }) {
  const [idea, setIdea] = useState(initial);
  pushIdea = setIdea;
  return <IdeaContextSection idea={idea} onIdeaChange={setIdea} />;
}

const md = (name: string, text: string) => new File([text], name, { type: 'text/markdown' });
const fileInput = () => screen.getByTestId<HTMLInputElement>('context-file-input');

/** The idea as the backend answers after taking `names` as files of 100 characters each. */
function withFiles(base: Idea, names: string[]): Idea {
  return {
    ...base,
    context_revision: base.context_revision + 1,
    context: makeIdeaContext(
      names.map((name, i) => makeIdeaFile({ id: `f${i}`, name, char_count: 100, byte_size: 1500 + i })),
    ),
  };
}

function stubNarrowWindow() {
  vi.stubGlobal('matchMedia', (query: string) => ({
    matches: query === '(max-width: 900px)',
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
  }));
}

describe('IdeaContextSection: the files of an awaiting idea', () => {
  it('lists the files with name, size and author, the usage, and warns before attaching', () => {
    const context = makeIdeaContext([
      makeIdeaFile({ id: 'f1', name: 'requisitos.md', char_count: 12345, byte_size: 13000 }),
      makeIdeaFile({ id: 'f2', name: 'glossario.markdown', char_count: 700, byte_size: 800, created_by: null }),
    ]);

    renderWithProviders(<Harness initial={awaiting({ context })} />);

    const section = screen.getByTestId('idea-context');
    expect(within(section).getByRole('heading', { name: 'Contexto' })).toBeInTheDocument();
    const list = within(section).getByRole('list', { name: 'Arquivos anexados' });
    const [first, second] = within(list).getAllByRole('listitem');
    expect(first).toHaveTextContent('requisitos.md');
    expect(first).toHaveTextContent('13 KB');
    expect(first).toHaveTextContent('12.345 caracteres · ana');
    expect(second).toHaveTextContent('glossario.markdown');
    expect(second).toHaveTextContent('800 B');
    expect(second).not.toHaveTextContent('·');
    expect(screen.getByTestId('context-usage')).toHaveTextContent('2 de 5 arquivos · 13.045 de 200.000 caracteres');
    expect(screen.getByRole('progressbar', { name: 'Caracteres usados do contexto' })).toHaveAttribute(
      'aria-valuenow',
      '13045',
    );
    const attach = screen.getByRole('button', { name: /Anexar arquivos/ });
    expect(attach).toHaveAccessibleDescription(/enviados ao agente.*visíveis a todas as pessoas do projeto.*senhas/);
    expect(fileInput()).toHaveAttribute('accept', '.md,.markdown,text/markdown');
    expect(fileInput()).toHaveAttribute('multiple');
  });

  it('says there is nothing attached yet, and still offers to attach', () => {
    renderWithProviders(<Harness initial={awaiting()} />);

    expect(screen.getByText('Nenhum arquivo anexado ainda.')).toBeInTheDocument();
    expect(screen.queryByText('Esta ideia não tem contexto anexado')).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Anexar arquivos/ })).toBeEnabled();
  });

  it('sends three valid files in one request and shows the idea the backend answered with', async () => {
    const base = awaiting();
    const added = withFiles(base, ['a.md', 'b.markdown', 'c.md']);
    const add = vi.spyOn(api, 'addIdeaFiles').mockResolvedValue({ idea: added, rejected: [] });
    renderWithProviders(<Harness initial={base} />);

    await user.upload(fileInput(), [md('a.md', '# A'), md('b.markdown', 'Olá'), md('c.md', '😀')]);

    await screen.findByText('c.md');
    expect(add).toHaveBeenCalledTimes(1);
    expect(add).toHaveBeenCalledWith(base.id, [
      { name: 'a.md', content: '# A' },
      { name: 'b.markdown', content: 'Olá' },
      { name: 'c.md', content: '😀' },
    ]);
    expect(screen.getAllByRole('listitem').map((item) => item.textContent)).toEqual([
      expect.stringContaining('a.md'),
      expect.stringContaining('b.markdown'),
      expect.stringContaining('c.md'),
    ]);
    expect(screen.getByTestId('context-usage')).toHaveTextContent('3 de 5 arquivos · 300 de 200.000 caracteres');
    expect(screen.queryByTestId('context-rejected')).not.toBeInTheDocument();
  });

  it('sends the valid .md and refuses the .pdf with its reason, without reading it', async () => {
    const base = awaiting();
    const add = vi.spyOn(api, 'addIdeaFiles').mockResolvedValue({ idea: withFiles(base, ['ok.md']), rejected: [] });
    const pdf = new File(['%PDF-1.7'], 'manual.pdf', { type: 'application/pdf' });
    const read = vi.spyOn(pdf, 'arrayBuffer');
    renderWithProviders(<Harness initial={base} />);

    await user.upload(fileInput(), [md('ok.md', 'Texto'), pdf]);

    const notice = await screen.findByTestId('context-rejected');
    expect(notice).toHaveTextContent('manual.pdf');
    expect(notice).toHaveTextContent('Só arquivos Markdown (.md ou .markdown) com nome de até 255 caracteres, sem caracteres de controle, são aceitos');
    expect(add).toHaveBeenCalledWith(base.id, [{ name: 'ok.md', content: 'Texto' }]);
    expect(read).not.toHaveBeenCalled();
    expect(screen.getByText('ok.md')).toBeInTheDocument();
  });

  it('refuses a file too big for any context by its size, without reading it, and still reads one at the ceiling', async () => {
    const base = awaiting();
    const add = vi.spyOn(api, 'addIdeaFiles').mockResolvedValue({ idea: withFiles(base, ['teto.md']), rejected: [] });
    // 200.000 characters of at most 4 UTF-8 bytes each, plus the 3 of the BOM, is the most that could still fit.
    const huge = md('dump.md', 'x');
    Object.defineProperty(huge, 'size', { value: 5_000_000 });
    const atCeiling = md('teto.md', 'x');
    Object.defineProperty(atCeiling, 'size', { value: 800_003 });
    const readHuge = vi.spyOn(huge, 'arrayBuffer');
    const readAtCeiling = vi.spyOn(atCeiling, 'arrayBuffer');
    renderWithProviders(<Harness initial={base} />);

    await user.upload(fileInput(), [huge, atCeiling]);

    const notice = await screen.findByTestId('context-rejected');
    expect(within(notice).getAllByRole('listitem').map((item) => item.textContent)).toEqual([
      'dump.md: O arquivo tem 5,0 MB, mais do que os 200.000 caracteres que cabem no contexto',
    ]);
    expect(readHuge).not.toHaveBeenCalled();
    expect(readAtCeiling).toHaveBeenCalledTimes(1);
    expect(add).toHaveBeenCalledWith(base.id, [{ name: 'teto.md', content: 'x' }]);
  });

  it.each([
    ['empty', md('vazio.md', ' \n\t'), 'O arquivo está vazio'],
    [
      'not UTF-8',
      new File([new Uint8Array([0x23, 0xff, 0xfe, 0x41])], 'latin.md'),
      'O arquivo não pôde ser lido como texto (UTF-8)',
    ],
    ['with control characters', md('bin.md', 'abc\u0000def'), 'O arquivo não pôde ser lido como texto (UTF-8)'],
  ])('refuses a file that is %s without sending it, and leaves the idea as it was', async (_label, file, message) => {
    const base = awaiting();
    const add = vi.spyOn(api, 'addIdeaFiles');
    renderWithProviders(<Harness initial={base} />);

    await user.upload(fileInput(), file);

    const notice = await screen.findByTestId('context-rejected');
    expect(notice).toHaveTextContent(file.name);
    expect(notice).toHaveTextContent(message);
    expect(add).not.toHaveBeenCalled();
    expect(screen.getByText('Nenhum arquivo anexado ainda.')).toBeInTheDocument();
  });

  it('refuses a repeated name, ignoring case, and tells how much still fits when the limits are hit', async () => {
    const context = makeIdeaContext([makeIdeaFile({ name: 'Notas.md', char_count: 199_990 })]);
    const add = vi.spyOn(api, 'addIdeaFiles');
    renderWithProviders(<Harness initial={awaiting({ context })} />);

    await user.upload(fileInput(), [md('notas.MD', 'x'), md('grande.md', 'x'.repeat(11))]);

    const notice = await screen.findByTestId('context-rejected');
    expect(notice).toHaveTextContent('Já existe um arquivo com esse nome no contexto');
    expect(notice).toHaveTextContent(
      'O arquivo tem 11 caracteres e o contexto só comporta mais 10 (máximo de 200.000)',
    );
    expect(add).not.toHaveBeenCalled();
  });

  it('refuses the sixth file telling the context is full', async () => {
    const context = makeIdeaContext(Array.from({ length: 5 }, (_, i) => makeIdeaFile({ id: `f${i}`, name: `f${i}.md` })));
    vi.spyOn(api, 'addIdeaFiles');
    renderWithProviders(<Harness initial={awaiting({ context })} />);

    await user.upload(fileInput(), md('sexto.md', 'x'));

    expect(await screen.findByTestId('context-rejected')).toHaveTextContent(
      'O contexto já tem 5 arquivos, o máximo: não cabe mais nenhum',
    );
  });

  it('joins the refusals of the browser and of the server, and keeps what the server took', async () => {
    const base = awaiting();
    const fromServer: IdeaFileRejection = { name: 'b.md', code: 'file_duplicate', message: 'Já existe (servidor)' };
    vi.spyOn(api, 'addIdeaFiles').mockResolvedValue({ idea: withFiles(base, ['a.md']), rejected: [fromServer] });
    renderWithProviders(<Harness initial={base} />);

    await user.upload(fileInput(), [md('a.md', 'um'), md('b.md', 'dois'), md('c.txt', 'três')]);

    const notice = await screen.findByTestId('context-rejected');
    expect(within(notice).getAllByRole('listitem').map((item) => item.textContent)).toEqual([
      expect.stringContaining('c.txt'),
      'b.md: Já existe (servidor)',
    ]);
    expect(screen.getByText('a.md')).toBeInTheDocument();
  });

  it('lets the refusals be dismissed', async () => {
    renderWithProviders(<Harness initial={awaiting()} />);
    await user.upload(fileInput(), md('notas.txt', 'x'));
    await screen.findByTestId('context-rejected');

    await user.click(screen.getByRole('button', { name: 'Dispensar aviso de arquivos recusados' }));

    expect(screen.queryByTestId('context-rejected')).not.toBeInTheDocument();
  });

  it('blocks attaching while the files are being sent', async () => {
    let finish: (value: Awaited<ReturnType<typeof api.addIdeaFiles>>) => void = () => undefined;
    vi.spyOn(api, 'addIdeaFiles').mockReturnValue(new Promise((resolve) => (finish = resolve)));
    const base = awaiting();
    renderWithProviders(<Harness initial={base} />);

    await user.upload(fileInput(), md('a.md', 'x'));

    const busy = await screen.findByRole('button', { name: /Anexando/ });
    expect(busy).toBeDisabled();
    await act(async () => finish({ idea: withFiles(base, ['a.md']), rejected: [] }));
    expect(screen.getByRole('button', { name: /Anexar arquivos/ })).toBeEnabled();
  });

  it('explains a 409 idea_already_started and reads the idea again so the section follows', async () => {
    vi.spyOn(api, 'addIdeaFiles').mockRejectedValue(apiError(409, 'idea_already_started'));
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const invalidate = vi.spyOn(client, 'invalidateQueries');
    const base = awaiting();
    renderWithProviders(<Harness initial={base} />, client);

    await user.upload(fileInput(), md('a.md', 'x'));

    expect(await screen.findByRole('alert')).toHaveTextContent('O refinamento já começou');
    await waitFor(() => expect(invalidate).toHaveBeenCalledWith({ queryKey: queryKeys.idea(base.id) }));
  });

  it('follows the idea when another participant attaches a file', () => {
    renderWithProviders(<Harness initial={awaiting()} />);
    expect(screen.queryByText('a.md')).not.toBeInTheDocument();

    act(() => pushIdea(withFiles(awaiting(), ['a.md'])));

    expect(screen.getByText('a.md')).toBeInTheDocument();
    expect(screen.getByTestId('context-usage')).toHaveTextContent('1 de 5 arquivos');
  });
});

describe('IdeaContextSection: ideas that are not awaiting', () => {
  it.each(['refining', 'closed', 'discarded'] as const)(
    'shows the files of a %s idea for reading only: no action, warning or usage',
    (status) => {
      const context = makeIdeaContext([makeIdeaFile({ name: 'requisitos.md' })]);

      renderWithProviders(<Harness initial={makeIdea({ status, context })} />);

      const section = screen.getByTestId('idea-context');
      expect(within(section).getByText('requisitos.md')).toBeInTheDocument();
      expect(within(section).queryByRole('button', { name: /Anexar/ })).not.toBeInTheDocument();
      expect(screen.queryByTestId('context-file-input')).not.toBeInTheDocument();
      expect(screen.queryByTestId('context-sensitive-warning')).not.toBeInTheDocument();
      expect(screen.queryByTestId('context-usage')).not.toBeInTheDocument();
    },
  );

  it('says an old idea has no context attached', () => {
    renderWithProviders(<Harness initial={makeIdea({ status: 'refining' })} />);

    expect(screen.getByText('Esta ideia não tem contexto anexado')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Anexar/ })).not.toBeInTheDocument();
  });

  it('removes the action when the refinement starts while the page is open', () => {
    renderWithProviders(<Harness initial={awaiting()} />);
    expect(screen.getByRole('button', { name: /Anexar arquivos/ })).toBeInTheDocument();

    act(() => pushIdea(makeIdea({ status: 'refining' })));

    expect(screen.queryByRole('button', { name: /Anexar arquivos/ })).not.toBeInTheDocument();
    expect(screen.getByText('Esta ideia não tem contexto anexado')).toBeInTheDocument();
  });
});

describe('IdeaContextSection: viewing a file', () => {
  const withOneFile = (overrides: Partial<Idea>) =>
    makeIdea({ context: makeIdeaContext([makeIdeaFile({ id: 'f1', name: 'requisitos.md' })]), ...overrides });

  it.each(['awaiting', 'refining', 'closed', 'discarded'] as const)(
    'opens the file of a %s idea in a read-only modal',
    async (status) => {
      const get = vi.spyOn(api, 'getIdeaFile').mockResolvedValue(makeIdeaFileContent({ content: '# Requisitos do relatório' }));
      renderWithProviders(<Harness initial={withOneFile({ status })} />);

      await user.click(screen.getByRole('button', { name: 'Ações de requisitos.md' }));
      await user.click(screen.getByRole('menuitem', { name: 'Visualizar' }));

      const dialog = screen.getByRole('dialog', { name: 'requisitos.md' });
      expect(await within(dialog).findByRole('heading', { name: 'Requisitos do relatório' })).toBeInTheDocument();
      expect(get).toHaveBeenCalledWith('i1', 'f1');
      expect(within(dialog).queryByRole('textbox')).not.toBeInTheDocument();
    },
  );

  it('closes with Esc and gives the focus back to the menu button that opened it', async () => {
    vi.spyOn(api, 'getIdeaFile').mockResolvedValue(makeIdeaFileContent());
    renderWithProviders(<Harness initial={withOneFile({ status: 'awaiting' })} />);
    const trigger = screen.getByRole('button', { name: 'Ações de requisitos.md' });
    await user.click(trigger);
    await user.click(screen.getByRole('menuitem', { name: 'Visualizar' }));
    await screen.findByRole('heading', { name: 'Notas' });

    await user.keyboard('{Escape}');

    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(trigger).toHaveFocus();
  });

  it('opens the viewer from the keyboard alone', async () => {
    vi.spyOn(api, 'getIdeaFile').mockResolvedValue(makeIdeaFileContent());
    renderWithProviders(<Harness initial={withOneFile({ status: 'refining' })} />);
    screen.getByRole('button', { name: 'Ações de requisitos.md' }).focus();

    await user.keyboard('{Enter}');
    expect(screen.getByRole('menuitem', { name: 'Visualizar' })).toHaveFocus();
    await user.keyboard('{Enter}');

    expect(screen.getByRole('dialog', { name: 'requisitos.md' })).toBeInTheDocument();
  });

  it('renders the viewer in the body, outside the side card that scrolls and is sticky', async () => {
    vi.spyOn(api, 'getIdeaFile').mockResolvedValue(makeIdeaFileContent());
    renderWithProviders(<Harness initial={withOneFile({ status: 'awaiting' })} />);

    await user.click(screen.getByRole('button', { name: 'Ações de requisitos.md' }));
    await user.click(screen.getByRole('menuitem', { name: 'Visualizar' }));

    expect(screen.getByTestId('idea-context')).not.toContainElement(screen.getByRole('dialog'));
  });
});

describe('IdeaContextSection: deleting a file', () => {
  const two = makeIdeaContext([
    makeIdeaFile({ id: 'f1', name: 'requisitos.md', char_count: 1000 }),
    makeIdeaFile({ id: 'f2', name: 'glossario.md', char_count: 500 }),
  ]);
  const one = makeIdeaContext([makeIdeaFile({ id: 'f2', name: 'glossario.md', char_count: 500 })]);

  async function pickDelete(name = 'requisitos.md') {
    await user.click(screen.getByRole('button', { name: `Ações de ${name}` }));
    await user.click(screen.getByRole('menuitem', { name: 'Excluir' }));
  }

  it('asks for confirmation, then removes the file, frees the room in the limits and focuses Anexar arquivos', async () => {
    const base = awaiting({ context: two });
    const del = vi.spyOn(api, 'deleteIdeaFile').mockResolvedValue({ ...base, context: one, context_revision: 2 });
    renderWithProviders(<Harness initial={base} />);
    expect(screen.getByTestId('context-usage')).toHaveTextContent('2 de 5 arquivos · 1.500 de 200.000 caracteres');

    await pickDelete();

    const dialog = screen.getByRole('dialog', { name: 'Excluir arquivo' });
    expect(dialog).toHaveTextContent('Excluir requisitos.md do contexto?');
    expect(del).not.toHaveBeenCalled();
    await user.click(within(dialog).getByRole('button', { name: 'Excluir' }));

    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(del).toHaveBeenCalledWith(base.id, 'f1');
    expect(screen.queryByText('requisitos.md')).not.toBeInTheDocument();
    expect(screen.getByText('glossario.md')).toBeInTheDocument();
    expect(screen.getByTestId('context-usage')).toHaveTextContent('1 de 5 arquivos · 500 de 200.000 caracteres');
    expect(screen.getByRole('button', { name: /Anexar arquivos/ })).toHaveFocus();
  });

  it('keeps the file and gives the focus back to the menu button when the person cancels', async () => {
    const del = vi.spyOn(api, 'deleteIdeaFile');
    renderWithProviders(<Harness initial={awaiting({ context: two })} />);
    const trigger = screen.getByRole('button', { name: 'Ações de requisitos.md' });

    await pickDelete();
    await user.click(screen.getByRole('button', { name: 'Cancelar' }));

    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(del).not.toHaveBeenCalled();
    expect(screen.getByText('requisitos.md')).toBeInTheDocument();
    expect(trigger).toHaveFocus();
  });

  it('drops the cached content of the deleted file', async () => {
    const base = awaiting({ context: two });
    vi.spyOn(api, 'deleteIdeaFile').mockResolvedValue({ ...base, context: one });
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    client.setQueryData(queryKeys.ideaFile(base.id, 'f1'), makeIdeaFileContent({ id: 'f1', content: 'conteudo-secreto' }));
    renderWithProviders(<Harness initial={base} />, client);

    await pickDelete();
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Excluir' }));

    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(client.getQueryState(queryKeys.ideaFile(base.id, 'f1'))).toBeUndefined();
  });

  it('reloads the idea and says so when the file was already deleted (404)', async () => {
    const base = awaiting({ context: two });
    vi.spyOn(api, 'deleteIdeaFile').mockRejectedValue(apiError(404, 'not_found', 'Arquivo não encontrado'));
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    client.setQueryData(queryKeys.idea(base.id), base);
    renderWithProviders(<Harness initial={base} />, client);

    await pickDelete();
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Excluir' }));

    expect(await screen.findByRole('alert')).toHaveTextContent('Este arquivo já tinha sido excluído por outra pessoa');
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(client.getQueryState(queryKeys.idea(base.id))?.isInvalidated).toBe(true);
  });

  it('reloads the idea and explains it when the refinement started meanwhile (409)', async () => {
    const base = awaiting({ context: two });
    vi.spyOn(api, 'deleteIdeaFile').mockRejectedValue(apiError(409, 'idea_already_started', 'O refinamento já começou'));
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    client.setQueryData(queryKeys.idea(base.id), base);
    renderWithProviders(<Harness initial={base} />, client);

    await pickDelete();
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Excluir' }));

    expect(await screen.findByRole('alert')).toHaveTextContent('O refinamento já começou: o contexto da ideia não pode mais ser alterado.');
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(client.getQueryState(queryKeys.idea(base.id))?.isInvalidated).toBe(true);
  });

  it('keeps the dialog open with the error of another failure, to try again', async () => {
    const base = awaiting({ context: two });
    const del = vi
      .spyOn(api, 'deleteIdeaFile')
      .mockRejectedValueOnce(apiError(500, 'internal_error', 'Falha ao excluir'))
      .mockResolvedValue({ ...base, context: one });
    renderWithProviders(<Harness initial={base} />);

    await pickDelete();
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Excluir' }));

    expect(await within(screen.getByRole('dialog')).findByRole('alert')).toHaveTextContent('Falha ao excluir');
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Excluir' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(del).toHaveBeenCalledTimes(2);
  });

  it('forgets the error of a failed delete when the person cancels it', async () => {
    const base = awaiting({ context: two });
    vi.spyOn(api, 'deleteIdeaFile').mockRejectedValue(apiError(500, 'internal_error', 'Falha ao excluir'));
    renderWithProviders(<Harness initial={base} />);

    await pickDelete();
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Excluir' }));
    expect(await within(screen.getByRole('dialog')).findByRole('alert')).toHaveTextContent('Falha ao excluir');
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Cancelar' }));

    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
    expect(screen.queryByText('Falha ao excluir')).not.toBeInTheDocument();
    expect(screen.getByText('requisitos.md')).toBeInTheDocument();
  });

  it.each([
    ['refining', 'O refinamento já começou: o contexto da ideia não pode mais ser alterado.'],
    ['closed', 'O refinamento já começou: o contexto da ideia não pode mais ser alterado.'],
    ['discarded', 'Esta ideia não está mais aguardando o refinamento: o contexto não pode ser alterado.'],
  ] as const)('shows Excluir unavailable, with the reason, once a %s idea started', async (status, reason) => {
    const del = vi.spyOn(api, 'deleteIdeaFile');
    renderWithProviders(<Harness initial={makeIdea({ status, context: two })} />);

    await user.click(screen.getByRole('button', { name: 'Ações de requisitos.md' }));
    const item = screen.getByRole('menuitem', { name: 'Excluir' });
    expect(item).toHaveAttribute('aria-disabled', 'true');
    expect(item).toHaveAccessibleDescription(reason);
    expect(screen.getByRole('menu')).toHaveTextContent(reason);
    await user.click(item);

    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(del).not.toHaveBeenCalled();
  });

  it('reaches the unavailable Excluir with the arrow keys, so its reason can be read', async () => {
    renderWithProviders(<Harness initial={makeIdea({ status: 'refining', context: two })} />);

    await user.click(screen.getByRole('button', { name: 'Ações de requisitos.md' }));
    expect(screen.getByRole('menuitem', { name: 'Visualizar' })).toHaveFocus();
    await user.keyboard('{ArrowDown}');

    expect(screen.getByRole('menuitem', { name: 'Excluir' })).toHaveFocus();
  });

  it('offers Excluir available while the idea awaits', async () => {
    renderWithProviders(<Harness initial={awaiting({ context: two })} />);

    await user.click(screen.getByRole('button', { name: 'Ações de requisitos.md' }));

    const item = screen.getByRole('menuitem', { name: 'Excluir' });
    expect(item).not.toHaveAttribute('aria-disabled');
    expect(screen.getByRole('menu')).not.toHaveTextContent('não pode mais ser alterado');
  });
});

describe('IdeaContextSection: narrow screens', () => {
  beforeEach(stubNarrowWindow);

  it('folds into a disclosure that starts open while the idea awaits', () => {
    const context = makeIdeaContext([makeIdeaFile({ name: 'a.md' })]);

    renderWithProviders(<Harness initial={awaiting({ context })} />);

    const section = screen.getByTestId('idea-context');
    expect(section.tagName).toBe('DETAILS');
    expect(section).toHaveAttribute('open');
    expect(within(section).getByText('Contexto (1 arquivo, 0 links)')).toBeInTheDocument();
    expect(within(section).getByRole('button', { name: /Anexar arquivos/ })).toBeVisible();
  });

  it('counts the links next to the files in the summary', () => {
    const context = makeIdeaContext(
      [makeIdeaFile({ name: 'a.md' })],
      [makeIdeaLink({ id: 'l1' }), makeIdeaLink({ id: 'l2', url: 'https://exemplo.com/b' })],
    );

    renderWithProviders(<Harness initial={awaiting({ context })} />);

    const section = screen.getByTestId('idea-context');
    expect(within(section).getByText('Contexto (1 arquivo, 2 links)')).toBeInTheDocument();
    expect(within(section).getByRole('button', { name: 'Adicionar link' })).toBeVisible();
  });

  it('starts closed once the refinement started, and closes when the idea leaves awaiting', () => {
    const context = makeIdeaContext([makeIdeaFile({ name: 'a.md' }), makeIdeaFile({ id: 'f2', name: 'b.md' })]);
    renderWithProviders(<Harness initial={awaiting({ context })} />);
    expect(screen.getByTestId('idea-context')).toHaveAttribute('open');

    act(() => pushIdea(makeIdea({ status: 'refining', context })));

    const section = screen.getByTestId('idea-context');
    expect(section).not.toHaveAttribute('open');
    expect(within(section).getByText('Contexto (2 arquivos, 0 links)')).toBeInTheDocument();
  });

  it('is reachable by Tab as the native <summary> of its <details>, which the browser toggles with Enter/Space', async () => {
    renderWithProviders(<Harness initial={makeIdea({ status: 'refining' })} />);
    const section = screen.getByTestId('idea-context');
    const summary = within(section).getByText(/^Contexto/);

    await user.tab();

    expect(summary).toHaveFocus();
    // jsdom does not run the browser's Enter/Space activation of a summary; the native element is what carries it.
    expect(summary.tagName).toBe('SUMMARY');
    expect(summary.parentElement).toBe(section);
    expect(section).not.toHaveAttribute('open');
    await user.click(summary);
    expect(section).toHaveAttribute('open');
  });

  it('is a plain section, not a disclosure, on wide screens', () => {
    vi.unstubAllGlobals();

    renderWithProviders(<Harness initial={awaiting()} />);

    expect(screen.getByTestId('idea-context').tagName).toBe('SECTION');
  });
});

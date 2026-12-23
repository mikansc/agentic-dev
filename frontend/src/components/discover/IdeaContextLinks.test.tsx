import { QueryClient } from '@tanstack/react-query';
import { act, screen, waitFor, within } from '@testing-library/react';
import { useState } from 'react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { queryKeys } from '../../hooks/useWebSocket';
import { api } from '../../services/api';
import { apiError } from '../../test/errors';
import { makeIdea, makeIdeaContext, makeIdeaFile, makeIdeaLink } from '../../test/factories';
import { renderWithProviders, setupUser } from '../../test/utils';
import type { Idea, IdeaLink } from '../../types/api';
import { IdeaContextSection } from './IdeaContextSection';

let user: ReturnType<typeof setupUser>;
// The harness hands out its setter so a test can play the idea arriving from the server (the WebSocket refetch).
let pushIdea: (next: Idea) => void;

beforeEach(() => {
  vi.restoreAllMocks();
  user = setupUser();
});

const awaiting = (links: IdeaLink[] = [], overrides: Partial<Idea> = {}) =>
  makeIdea({ status: 'awaiting', messages: [], started_at: null, context: makeIdeaContext([], links), ...overrides });

function Harness({ initial }: { initial: Idea }) {
  const [idea, setIdea] = useState(initial);
  pushIdea = setIdea;
  return <IdeaContextSection idea={idea} onIdeaChange={setIdea} />;
}

/** The idea as the backend answers once its links are `links`. */
const withLinks = (base: Idea, links: IdeaLink[]): Idea => ({
  ...base,
  context_revision: base.context_revision + 1,
  context: makeIdeaContext(base.context.files, links),
});

const links = () => screen.getByRole('region', { name: 'Links' });
const field = (name: string) => within(links()).getByRole('textbox', { name });

async function fill(url: string, title = '', description = '') {
  if (url) await user.type(field('Endereço'), url);
  if (title) await user.type(field('Título (opcional)'), title);
  if (description) await user.type(field('Descrição (opcional)'), description);
}

describe('IdeaContextLinks: the links of an awaiting idea', () => {
  it('lists each link as a link to a new tab, with title or address, description, author and the usage', () => {
    const context = makeIdeaContext(
      [],
      [
        makeIdeaLink({ id: 'l1', url: 'https://exemplo.com/docs', title: 'Documentação', description: 'Guia da API' }),
        makeIdeaLink({ id: 'l2', url: 'http://wiki.interno/produto', title: null, description: null, created_by: null }),
      ],
    );

    renderWithProviders(<Harness initial={awaiting([], { context })} />);

    const list = within(links()).getByRole('list', { name: 'Links anexados' });
    const [first, second] = within(list).getAllByRole('listitem');
    const titled = within(first as HTMLElement).getByRole('link', { name: 'Documentação' });
    expect(titled).toHaveAttribute('href', 'https://exemplo.com/docs');
    expect(titled).toHaveAttribute('target', '_blank');
    expect(titled).toHaveAttribute('rel', 'noopener noreferrer');
    expect(first).toHaveTextContent('https://exemplo.com/docs');
    expect(first).toHaveTextContent('Guia da API');
    expect(first).toHaveTextContent('ana');
    const bare = within(second as HTMLElement).getByRole('link', { name: 'http://wiki.interno/produto' });
    expect(bare).toHaveAttribute('href', 'http://wiki.interno/produto');
    expect(bare).toHaveAttribute('target', '_blank');
    expect(second).not.toHaveTextContent('ana');
    expect(screen.getByTestId('links-usage')).toHaveTextContent('2 de 10 links');
  });

  it('shows an address that is not http or https as plain text, never as a link', () => {
    const context = makeIdeaContext([], [makeIdeaLink({ url: 'javascript:alert(1)', title: null })]);

    renderWithProviders(<Harness initial={awaiting([], { context })} />);

    expect(within(links()).queryByRole('link')).not.toBeInTheDocument();
    expect(within(links()).getByText('javascript:alert(1)')).toBeInTheDocument();
  });

  it('says there is no link yet and still offers the form', () => {
    renderWithProviders(<Harness initial={awaiting()} />);

    expect(within(links()).getByText('Nenhum link anexado ainda.')).toBeInTheDocument();
    expect(screen.getByTestId('links-usage')).toHaveTextContent('0 de 10 links');
    expect(within(links()).getByRole('button', { name: 'Adicionar link' })).toBeEnabled();
  });

  it('sends address, title and description, shows the idea the backend answered with and clears the form', async () => {
    const base = awaiting();
    const added = withLinks(base, [
      makeIdeaLink({ url: 'https://exemplo.com/a', title: 'Título', description: 'Descrição' }),
    ]);
    const add = vi.spyOn(api, 'addIdeaLink').mockResolvedValue(added);
    renderWithProviders(<Harness initial={base} />);

    await fill('https://exemplo.com/a', 'Título', 'Descrição');
    await user.click(within(links()).getByRole('button', { name: 'Adicionar link' }));

    expect(await within(links()).findByRole('link', { name: 'Título' })).toHaveAttribute('href', 'https://exemplo.com/a');
    expect(add).toHaveBeenCalledTimes(1);
    expect(add).toHaveBeenCalledWith(base.id, {
      url: 'https://exemplo.com/a',
      title: 'Título',
      description: 'Descrição',
    });
    expect(screen.getByTestId('links-usage')).toHaveTextContent('1 de 10 links');
    expect(field('Endereço')).toHaveValue('');
    expect(field('Título (opcional)')).toHaveValue('');
    expect(field('Descrição (opcional)')).toHaveValue('');
  });

  it('accepts the address alone, with the form submitted by Enter', async () => {
    const base = awaiting();
    const add = vi.spyOn(api, 'addIdeaLink').mockResolvedValue(withLinks(base, [makeIdeaLink({ title: null })]));
    renderWithProviders(<Harness initial={base} />);

    await user.type(field('Endereço'), 'http://wiki.interno/x{Enter}');

    await within(links()).findByRole('link');
    expect(add).toHaveBeenCalledWith(base.id, { url: 'http://wiki.interno/x', title: '', description: '' });
  });

  it('stops a blank address in the browser, with its reason, and does not call the API', async () => {
    const add = vi.spyOn(api, 'addIdeaLink');
    renderWithProviders(<Harness initial={awaiting()} />);

    await user.type(field('Endereço'), '  ');
    await user.click(within(links()).getByRole('button', { name: 'Adicionar link' }));

    expect(within(links()).getByRole('alert')).toHaveTextContent('Informe o endereço do link');
    expect(add).not.toHaveBeenCalled();
    await user.type(field('Endereço'), 'x');
    expect(within(links()).queryByRole('alert')).not.toBeInTheDocument();
  });

  it.each([
    ['link_invalid', 422, 'O endereço precisa começar com http:// ou https://, ter um servidor e não ter espaços'],
    ['link_duplicate', 422, 'Esse endereço já está nos links do contexto, sem diferenciar maiúsculas'],
    ['idea_context_limit', 409, 'O contexto já tem 10 links, o máximo: remova um para adicionar outro'],
  ])('shows the reason of a %s refusal from the backend and keeps what was typed', async (code, status, reason) => {
    vi.spyOn(api, 'addIdeaLink').mockRejectedValue(apiError(status, code, reason));
    renderWithProviders(<Harness initial={awaiting()} />);

    await fill('ftp://exemplo.com', 'Meu título');
    await user.click(within(links()).getByRole('button', { name: 'Adicionar link' }));

    expect(await within(links()).findByRole('alert')).toHaveTextContent(reason);
    expect(field('Endereço')).toHaveValue('ftp://exemplo.com');
    expect(field('Título (opcional)')).toHaveValue('Meu título');
    expect(within(links()).getByText('Nenhum link anexado ainda.')).toBeInTheDocument();
  });

  it('cuts a pasted text at the request caps, so the backend answers link_invalid in Portuguese', async () => {
    const add = vi.spyOn(api, 'addIdeaLink').mockRejectedValue(apiError(422, 'link_invalid', 'Grande demais'));
    renderWithProviders(<Harness initial={awaiting()} />);

    await user.click(field('Endereço'));
    await user.paste(`https://exemplo.com/${'a'.repeat(10_100)}`);
    await user.click(field('Título (opcional)'));
    await user.paste('t'.repeat(5_100));
    await user.click(field('Descrição (opcional)'));
    await user.paste('d'.repeat(5_100));
    await user.click(within(links()).getByRole('button', { name: 'Adicionar link' }));

    expect(await within(links()).findByRole('alert')).toHaveTextContent('Grande demais');
    const [, sent] = add.mock.calls[0] ?? [];
    expect(sent?.url).toHaveLength(10_000);
    expect(sent?.title).toHaveLength(5_000);
    expect(sent?.description).toHaveLength(5_000);
  });

  it('clears the refusal as soon as the person edits a field', async () => {
    vi.spyOn(api, 'addIdeaLink').mockRejectedValue(apiError(422, 'link_invalid', 'Endereço inválido'));
    renderWithProviders(<Harness initial={awaiting()} />);
    await fill('x');
    await user.click(within(links()).getByRole('button', { name: 'Adicionar link' }));
    await within(links()).findByRole('alert');

    await user.type(field('Endereço'), 'y');

    expect(within(links()).queryByRole('alert')).not.toBeInTheDocument();
  });

  it('blocks adding while the link is being sent', async () => {
    let finish: (value: Idea) => void = () => undefined;
    vi.spyOn(api, 'addIdeaLink').mockReturnValue(new Promise((resolve) => (finish = resolve)));
    const base = awaiting();
    renderWithProviders(<Harness initial={base} />);
    await fill('https://exemplo.com');

    await user.click(within(links()).getByRole('button', { name: 'Adicionar link' }));

    expect(await within(links()).findByRole('button', { name: 'Adicionando…' })).toBeDisabled();
    await act(async () => finish(withLinks(base, [makeIdeaLink()])));
    expect(within(links()).getByRole('button', { name: 'Adicionar link' })).toBeEnabled();
  });

  it('explains a 409 idea_already_started and reads the idea again so the section follows', async () => {
    vi.spyOn(api, 'addIdeaLink').mockRejectedValue(apiError(409, 'idea_already_started'));
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const invalidate = vi.spyOn(client, 'invalidateQueries');
    const base = awaiting();
    renderWithProviders(<Harness initial={base} />, client);
    await fill('https://exemplo.com');

    await user.click(within(links()).getByRole('button', { name: 'Adicionar link' }));

    expect(await within(links()).findByRole('alert')).toHaveTextContent('O refinamento já começou');
    await waitFor(() => expect(invalidate).toHaveBeenCalledWith({ queryKey: queryKeys.idea(base.id) }));
  });

  it('follows the idea when another participant adds or removes a link', () => {
    renderWithProviders(<Harness initial={awaiting()} />);

    act(() => pushIdea(withLinks(awaiting(), [makeIdeaLink({ id: 'l9', title: 'De outra pessoa' })])));
    expect(within(links()).getByRole('link', { name: 'De outra pessoa' })).toBeInTheDocument();
    expect(screen.getByTestId('links-usage')).toHaveTextContent('1 de 10 links');

    act(() => pushIdea(withLinks(awaiting(), [])));
    expect(within(links()).queryByRole('link')).not.toBeInTheDocument();
  });
});

describe('IdeaContextLinks: removing a link', () => {
  const link = makeIdeaLink({ id: 'l1', url: 'https://exemplo.com/a', title: 'Documentação' });
  const remove = () => within(links()).getByRole('button', { name: 'Remover o link Documentação' });

  it('asks for a confirmation first and removes nothing when it is cancelled', async () => {
    const del = vi.spyOn(api, 'removeIdeaLink');
    renderWithProviders(<Harness initial={awaiting([link])} />);

    await user.click(remove());
    const dialog = screen.getByRole('dialog', { name: 'Remover link' });
    expect(dialog).toHaveTextContent('Documentação');
    expect(del).not.toHaveBeenCalled();
    await user.click(within(dialog).getByRole('button', { name: 'Cancelar' }));

    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(del).not.toHaveBeenCalled();
    expect(within(links()).getByRole('link', { name: 'Documentação' })).toBeInTheDocument();
  });

  it('removes the link once confirmed and shows the idea the backend answered with', async () => {
    const base = awaiting([link]);
    const del = vi.spyOn(api, 'removeIdeaLink').mockResolvedValue(withLinks(base, []));
    renderWithProviders(<Harness initial={base} />);

    await user.click(remove());
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Remover' }));

    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(del).toHaveBeenCalledWith(base.id, 'l1');
    expect(within(links()).queryByRole('link')).not.toBeInTheDocument();
    expect(screen.getByTestId('links-usage')).toHaveTextContent('0 de 10 links');
  });

  it('shows the reason inside the dialog when the removal fails and keeps the link', async () => {
    vi.spyOn(api, 'removeIdeaLink').mockRejectedValue(apiError(500, 'internal_error', 'Falha ao remover'));
    renderWithProviders(<Harness initial={awaiting([link])} />);

    await user.click(remove());
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Remover' }));

    expect(await within(screen.getByRole('dialog')).findByRole('alert')).toHaveTextContent('Falha ao remover');
    expect(within(links()).getByRole('link', { name: 'Documentação' })).toBeInTheDocument();
  });

  it('closes the dialog when the link is gone from under it (removed by another person)', async () => {
    const base = awaiting([link]);
    renderWithProviders(<Harness initial={base} />);
    await user.click(remove());
    expect(screen.getByRole('dialog')).toBeInTheDocument();

    act(() => pushIdea(withLinks(base, [])));

    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });

  it('reads the idea again when the link was already gone (404)', async () => {
    vi.spyOn(api, 'removeIdeaLink').mockRejectedValue(apiError(404, 'not_found', 'Link não encontrado'));
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const invalidate = vi.spyOn(client, 'invalidateQueries');
    const base = awaiting([link]);
    renderWithProviders(<Harness initial={base} />, client);

    await user.click(remove());
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Remover' }));

    await waitFor(() => expect(invalidate).toHaveBeenCalledWith({ queryKey: queryKeys.idea(base.id) }));
  });
});

describe('IdeaContextLinks: ideas that are not awaiting', () => {
  const link = makeIdeaLink({ title: 'Documentação', description: 'Guia da API' });

  it.each(['refining', 'closed', 'discarded'] as const)(
    'shows the links of a %s idea for reading only: no form, usage or Remover',
    (status) => {
      const context = makeIdeaContext([], [link]);

      renderWithProviders(<Harness initial={makeIdea({ status, context })} />);

      const section = screen.getByRole('region', { name: 'Links' });
      expect(within(section).getByRole('link', { name: 'Documentação' })).toHaveAttribute('target', '_blank');
      expect(within(section).getByText('Guia da API')).toBeInTheDocument();
      expect(within(section).queryByRole('button')).not.toBeInTheDocument();
      expect(within(section).queryByRole('textbox')).not.toBeInTheDocument();
      expect(screen.queryByTestId('links-usage')).not.toBeInTheDocument();
    },
  );

  it('removes the form and Remover, and the open dialog, when the refinement starts while the page is open', async () => {
    const base = awaiting([link]);
    renderWithProviders(<Harness initial={base} />);
    await user.click(within(links()).getByRole('button', { name: 'Remover o link Documentação' }));
    expect(screen.getByRole('dialog')).toBeInTheDocument();

    act(() => pushIdea(makeIdea({ status: 'refining', context: base.context })));

    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(within(links()).queryByRole('button')).not.toBeInTheDocument();
    expect(within(links()).queryByRole('textbox')).not.toBeInTheDocument();
    expect(within(links()).getByRole('link', { name: 'Documentação' })).toBeInTheDocument();
  });

  it('leaves the Links part out when there is none, and says the context is empty only with no file either', () => {
    const { unmount } = renderWithProviders(<Harness initial={makeIdea({ status: 'refining' })} />);
    expect(screen.queryByRole('region', { name: 'Links' })).not.toBeInTheDocument();
    expect(screen.getByText('Esta ideia não tem contexto anexado')).toBeInTheDocument();
    unmount();

    const onlyLinks = makeIdea({ status: 'refining', context: makeIdeaContext([], [link]) });
    renderWithProviders(<Harness initial={onlyLinks} />);
    expect(screen.queryByText('Esta ideia não tem contexto anexado')).not.toBeInTheDocument();
    expect(screen.queryByRole('region', { name: 'Arquivos' })).not.toBeInTheDocument();
    expect(screen.getByRole('region', { name: 'Links' })).toBeInTheDocument();
  });

  it('keeps showing the files part when only files are attached', () => {
    const files = makeIdeaContext([makeIdeaFile({ name: 'notas.md' })]);

    renderWithProviders(<Harness initial={makeIdea({ status: 'refining', context: files })} />);

    expect(screen.getByRole('region', { name: 'Arquivos' })).toHaveTextContent('notas.md');
    expect(screen.queryByRole('region', { name: 'Links' })).not.toBeInTheDocument();
    expect(screen.queryByText('Esta ideia não tem contexto anexado')).not.toBeInTheDocument();
  });
});

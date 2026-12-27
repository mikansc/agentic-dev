import { screen, within } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { makeIdea, makeIdeaContext, makeIdeaFile, makeIdeaLink } from '../../test/factories';
import { renderWithProviders, setupUser } from '../../test/utils';
import type { Idea } from '../../types/api';
import { START_TEXT_EXCERPT, StartRefinementDialog } from './StartRefinementDialog';

const user = setupUser();

const awaiting = (overrides: Partial<Idea> = {}) =>
  makeIdea({ status: 'awaiting', messages: [], started_at: null, initial_text: 'Exportar relatórios em PDF', ...overrides });

function open(idea: Idea, props: Partial<Parameters<typeof StartRefinementDialog>[0]> = {}) {
  const onConfirm = vi.fn();
  const onCancel = vi.fn();
  renderWithProviders(<StartRefinementDialog idea={idea} onConfirm={onConfirm} onCancel={onCancel} {...props} />);
  return { onConfirm, onCancel };
}

describe('StartRefinementDialog', () => {
  it('summarizes the text, each file with name and size and each link with title or address, and warns of the freeze', () => {
    const context = makeIdeaContext(
      [makeIdeaFile({ id: 'f1', name: 'requisitos.md', byte_size: 2048 }), makeIdeaFile({ id: 'f2', name: 'nota.md', byte_size: 512 })],
      [
        makeIdeaLink({ id: 'l1', url: 'https://exemplo.com/docs', title: 'Documentação' }),
        makeIdeaLink({ id: 'l2', url: 'http://wiki.interno/produto', title: null }),
      ],
    );

    open(awaiting({ context }));

    const dialog = screen.getByRole('dialog', { name: 'Iniciar refinamento' });
    expect(within(dialog).getByTestId('start-text')).toHaveTextContent('Exportar relatórios em PDF');
    const files = within(dialog).getByRole('list', { name: 'Arquivos que serão enviados' });
    expect(within(files).getAllByRole('listitem').map((li) => li.textContent)).toEqual([
      'requisitos.md 2,0 KB',
      'nota.md 512 B',
    ]);
    const links = within(dialog).getByRole('list', { name: 'Links que serão enviados' });
    expect(within(links).getAllByRole('listitem').map((li) => li.textContent)).toEqual([
      'Documentação',
      'http://wiki.interno/produto',
    ]);
    expect(dialog).toHaveTextContent('não poderão ser alterados');
  });

  it('keeps the freeze copy about text, files and links only, never presenting the title as locked', () => {
    open(awaiting({ title: 'Título distinto do texto' }));

    const dialog = screen.getByRole('dialog', { name: 'Iniciar refinamento' });
    expect(dialog).toHaveTextContent('o texto, os arquivos e os links não poderão ser alterados');
    expect(dialog).not.toHaveTextContent(/t[íi]tulo/i);
  });

  it('starts an idea without context and says there is none', () => {
    const { onConfirm } = open(awaiting());

    expect(screen.getByText('Nenhum arquivo anexado.')).toBeInTheDocument();
    expect(screen.getByText('Nenhum link anexado.')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Iniciar refinamento' })).toBeEnabled();
    expect(onConfirm).not.toHaveBeenCalled();
  });

  it('renders the text as Markdown', () => {
    open(awaiting({ initial_text: '# Titulo\n\n- um\n- dois' }));

    const box = screen.getByTestId('start-text');
    expect(within(box).getByRole('heading', { name: 'Titulo' })).toBeInTheDocument();
    expect(within(box).getAllByRole('listitem').map((li) => li.textContent)).toEqual(['um', 'dois']);
  });

  it('cuts a long text to an excerpt that expands and folds back', async () => {
    const text = `${'a'.repeat(START_TEXT_EXCERPT)}FIM DO TEXTO`;
    open(awaiting({ initial_text: text }));

    expect(screen.getByTestId('start-text').textContent).toBe(`${'a'.repeat(START_TEXT_EXCERPT)}…`);
    await user.click(screen.getByRole('button', { name: 'Mostrar o texto completo' }));
    expect(screen.getByTestId('start-text').textContent).toBe(text);
    await user.click(screen.getByRole('button', { name: 'Mostrar menos' }));
    expect(screen.getByTestId('start-text').textContent).toBe(`${'a'.repeat(START_TEXT_EXCERPT)}…`);
  });

  it('shows the cut excerpt as plain text, so an open code fence cannot swallow it, and Markdown once expanded', async () => {
    const text = `\`\`\`\n${'a'.repeat(START_TEXT_EXCERPT)}\nfim\n\`\`\``;
    open(awaiting({ initial_text: text }));

    const box = screen.getByTestId('start-text');
    expect(box.querySelector('pre')).toBeNull();
    expect(box.textContent?.endsWith('…')).toBe(true);
    await user.click(screen.getByRole('button', { name: 'Mostrar o texto completo' }));
    expect(box.querySelector('pre')).not.toBeNull();
  });

  it('shows a short text whole, without the expand button', () => {
    open(awaiting({ initial_text: 'a'.repeat(START_TEXT_EXCERPT) }));

    expect(screen.getByTestId('start-text').textContent).toBe('a'.repeat(START_TEXT_EXCERPT));
    expect(screen.queryByRole('button', { name: 'Mostrar o texto completo' })).not.toBeInTheDocument();
  });

  it('confirms once and cancels without confirming', async () => {
    const { onConfirm, onCancel } = open(awaiting());

    await user.click(screen.getByRole('button', { name: 'Cancelar' }));
    expect(onCancel).toHaveBeenCalledTimes(1);
    expect(onConfirm).not.toHaveBeenCalled();
    await user.click(screen.getByRole('button', { name: 'Iniciar refinamento' }));
    expect(onConfirm).toHaveBeenCalledTimes(1);
  });

  it('disables the confirmation while the request runs', () => {
    open(awaiting(), { pending: true });

    expect(screen.getByRole('button', { name: 'Iniciar refinamento' })).toBeDisabled();
  });

  it('announces a refusal in the dialog and keeps the confirmation available for another try', () => {
    open(awaiting(), { error: 'Runner offline: conecte um Runner ao projeto.' });

    expect(screen.getByRole('alert')).toHaveTextContent('Runner offline: conecte um Runner ao projeto.');
    expect(screen.getByRole('button', { name: 'Iniciar refinamento' })).toBeEnabled();
  });

  it('tells that the summary is the new one after the idea changed, and only then', () => {
    const { unmount } = renderWithProviders(
      <StartRefinementDialog idea={awaiting()} onConfirm={vi.fn()} onCancel={vi.fn()} />,
    );
    expect(screen.queryByTestId('start-changed')).not.toBeInTheDocument();
    unmount();

    renderWithProviders(
      <StartRefinementDialog idea={awaiting({ initial_text: 'Texto novo' })} changed onConfirm={vi.fn()} onCancel={vi.fn()} />,
    );
    expect(screen.getByTestId('start-changed')).toHaveTextContent('O resumo abaixo é o atual');
    expect(screen.getByTestId('start-text')).toHaveTextContent('Texto novo');
  });
});

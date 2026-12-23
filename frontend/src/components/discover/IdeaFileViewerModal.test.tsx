import { QueryClient } from '@tanstack/react-query';
import { screen, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { queryKeys } from '../../hooks/useWebSocket';
import { api } from '../../services/api';
import { apiError } from '../../test/errors';
import { makeIdea, makeIdeaFile, makeIdeaFileContent } from '../../test/factories';
import { renderWithProviders, setupUser } from '../../test/utils';
import { IdeaFileViewerModal } from './IdeaFileViewerModal';

let user: ReturnType<typeof setupUser>;

beforeEach(() => {
  vi.restoreAllMocks();
  user = setupUser();
});

afterEach(() => {
  delete (window as { pwned?: unknown }).pwned;
});

const file = makeIdeaFile({ id: 'f1', name: 'requisitos.md', char_count: 1234, byte_size: 2048 });

function open(onClose = vi.fn(), client?: QueryClient) {
  return { onClose, ...renderWithProviders(<IdeaFileViewerModal ideaId="i1" file={file} onClose={onClose} />, client ?? {}) };
}

describe('IdeaFileViewerModal', () => {
  it('reads the file of the idea and shows its Markdown formatted, with no way to edit it', async () => {
    const get = vi
      .spyOn(api, 'getIdeaFile')
      .mockResolvedValue(makeIdeaFileContent({ id: 'f1', content: '# Requisitos\n\n- um\n- dois\n\n**forte**' }));

    open();

    const dialog = screen.getByRole('dialog', { name: 'requisitos.md' });
    expect(await within(dialog).findByRole('heading', { name: 'Requisitos' })).toBeInTheDocument();
    expect(get).toHaveBeenCalledWith('i1', 'f1');
    expect(within(dialog).getAllByRole('listitem')).toHaveLength(2);
    expect(within(dialog).getByText('forte').tagName).toBe('STRONG');
    expect(dialog).toHaveTextContent('1.234 caracteres · 2,0 KB · somente leitura');
    expect(within(dialog).queryByRole('textbox')).not.toBeInTheDocument();
    expect(within(dialog).queryByRole('button', { name: /Editar|Salvar|Excluir/ })).not.toBeInTheDocument();
  });

  it('runs no HTML or script and loads no image: they are dropped or turned into text links', async () => {
    const content = [
      '<script>window.pwned = 1</script>',
      '<img src="https://rastreador.exemplo/a.png" onerror="window.pwned = 2">',
      '<iframe src="https://rastreador.exemplo/frame"></iframe>',
      '',
      '![diagrama](https://rastreador.exemplo/pixel.png)',
      '',
      '[manual](https://exemplo.com/manual)',
    ].join('\n');
    vi.spyOn(api, 'getIdeaFile').mockResolvedValue(makeIdeaFileContent({ content }));

    open();

    const image = await screen.findByRole('link', { name: 'diagrama' });
    expect(document.querySelectorAll('script, img, iframe')).toHaveLength(0);
    expect((window as { pwned?: unknown }).pwned).toBeUndefined();
    expect(image).toHaveAttribute('href', 'https://rastreador.exemplo/pixel.png');
    for (const link of screen.getAllByRole('link')) {
      expect(link).toHaveAttribute('target', '_blank');
      expect(link).toHaveAttribute('rel', 'noopener noreferrer nofollow');
    }
  });

  it('closes with Escape', async () => {
    vi.spyOn(api, 'getIdeaFile').mockResolvedValue(makeIdeaFileContent());
    const { onClose } = open();
    await screen.findByRole('heading', { name: 'Notas' });

    await user.keyboard('{Escape}');

    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it('says so, and reads the idea again, when the file was deleted meanwhile (404)', async () => {
    vi.spyOn(api, 'getIdeaFile').mockRejectedValue(apiError(404, 'not_found', 'Arquivo não encontrado'));
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    client.setQueryData(queryKeys.idea('i1'), makeIdea({ id: 'i1' }));

    open(vi.fn(), client);

    expect(await screen.findByText(/não existe mais/)).toBeInTheDocument();
    expect(client.getQueryState(queryKeys.idea('i1'))?.isInvalidated).toBe(true);
    expect(screen.queryByRole('button', { name: 'Tentar novamente' })).not.toBeInTheDocument();
  });

  it('shows another failure with a retry that reads the file again', async () => {
    const get = vi
      .spyOn(api, 'getIdeaFile')
      .mockRejectedValueOnce(apiError(500, 'internal_error', 'Falha ao ler o arquivo'))
      .mockResolvedValue(makeIdeaFileContent({ content: 'Texto lido' }));
    open();

    expect(await screen.findByRole('alert')).toHaveTextContent('Falha ao ler o arquivo');
    await user.click(screen.getByRole('button', { name: 'Tentar novamente' }));

    expect(await screen.findByText('Texto lido')).toBeInTheDocument();
    expect(get).toHaveBeenCalledTimes(2);
  });

  it('writes neither the name nor the content of the file to the console', async () => {
    const consoles = (['log', 'info', 'warn', 'error', 'debug'] as const).map((method) =>
      vi.spyOn(console, method).mockImplementation(() => undefined),
    );
    vi.spyOn(api, 'getIdeaFile').mockResolvedValue(makeIdeaFileContent({ content: 'conteudo-secreto' }));

    open();
    await screen.findByText('conteudo-secreto');

    const written = consoles.flatMap((spy) => spy.mock.calls.flat()).map(String).join(' ');
    expect(written).not.toContain('conteudo-secreto');
    expect(written).not.toContain('requisitos.md');
  });
});

import { screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { api } from '../../services/api';
import { emptyPipeline, makeProject, renderWithProviders, withProject } from '../../test/utils';
import { IdeaComposer } from './IdeaComposer';
import type { IdeaSource, IdeaSourceScreenProps } from './ideaSources';
import { ImportIdeasModal } from './ImportIdeasModal';

function FakeScreen({ projectId, onImport }: IdeaSourceScreenProps) {
  return (
    <button type="button" onClick={() => onImport(`Ideia de ${projectId}`)}>
      Entregar texto
    </button>
  );
}

const fake: IdeaSource = { id: 'fake', label: 'Fonte fictícia', description: 'Só para o teste.', Screen: FakeScreen };

const importButton = () => screen.findByRole('button', { name: 'Importar ideias' });
const issuesCta = () => screen.getByRole('button', { name: 'Abrir Issues do repositório' });

function renderComposer({ online = true, sources }: { online?: boolean; sources?: IdeaSource[] } = {}) {
  vi.spyOn(api, 'getPipeline').mockResolvedValue(emptyPipeline());
  return renderWithProviders(
    withProject(<IdeaComposer projectId="p1" sources={sources} />, makeProject({ runner_online: online })),
    { route: '/projects/p1/discover' },
  );
}

beforeEach(() => {
  vi.restoreAllMocks();
});

describe('ImportIdeasModal', () => {
  it('lists the issues source with its call to action by default', () => {
    renderWithProviders(<ImportIdeasModal projectId="p1" onClose={() => {}} onImport={() => {}} />);
    expect(screen.getByRole('dialog', { name: 'Importar ideias' })).toBeInTheDocument();
    expect(screen.getByText('Issues do repositório')).toBeInTheDocument();
    expect(issuesCta()).toHaveTextContent('Abrir');
  });

  it('opens the screen of the source and goes back to the list', async () => {
    renderWithProviders(<ImportIdeasModal projectId="p1" onClose={() => {}} onImport={() => {}} sources={[fake]} />);
    await userEvent.click(screen.getByRole('button', { name: 'Abrir Fonte fictícia' }));
    expect(screen.getByRole('button', { name: 'Entregar texto' })).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Voltar' }));
    expect(screen.queryByRole('button', { name: 'Entregar texto' })).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Abrir Fonte fictícia' })).toBeInTheDocument();
  });
});

describe('Importar ideias in the composer', () => {
  it('opens the modal without submitting the form', async () => {
    const create = vi.spyOn(api, 'createIdea');
    renderComposer();
    await userEvent.type(screen.getByLabelText('Descreva sua ideia'), 'Rascunho');
    const button = await importButton();
    expect(button).toHaveAttribute('type', 'button');
    await userEvent.click(button);
    expect(screen.getByRole('dialog', { name: 'Importar ideias' })).toBeInTheDocument();
    expect(create).not.toHaveBeenCalled();
    expect(screen.getByLabelText('Descreva sua ideia')).toHaveValue('Rascunho');
  });

  it('lists issues with the runner offline and no discover agent', async () => {
    vi.spyOn(api, 'listGitHubLabels').mockResolvedValue({ items: [], truncated: false });
    const list = vi.spyOn(api, 'listGitHubIssues').mockResolvedValue({
      items: [
        {
          number: 7,
          title: 'Exportar PDF',
          html_url: 'https://github.com/acme/demo/issues/7',
          labels: [],
          created_at: '2026-10-28T12:00:00Z',
          comments: 0,
          body: null,
        },
      ],
      next_page: null,
      truncated: false,
    });
    renderComposer({ online: false });
    expect(await screen.findByText(/runner offline/i)).toBeInTheDocument();
    expect(await screen.findByText(/Configurar em Propriedades/)).toBeInTheDocument();
    const button = await importButton();
    expect(button).toBeEnabled();
    await userEvent.click(button);
    await userEvent.click(issuesCta());
    expect(await screen.findByText('Exportar PDF')).toBeInTheDocument();
    expect(list).toHaveBeenCalledWith('p1', 1, { q: '', labels: [], order: 'desc' }, expect.any(AbortSignal));
  });

  it('closes on the modal close button and keeps the text', async () => {
    renderComposer({ sources: [fake] });
    await userEvent.type(screen.getByLabelText('Descreva sua ideia'), 'Rascunho');
    await userEvent.click(await importButton());
    await userEvent.click(screen.getByRole('button', { name: 'Fechar' }));
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(screen.getByLabelText('Descreva sua ideia')).toHaveValue('Rascunho');
  });

  it('receives the text of an injected source and closes the modal', async () => {
    const create = vi.spyOn(api, 'createIdea');
    renderComposer({ sources: [fake] });
    await userEvent.click(await importButton());
    await userEvent.click(screen.getByRole('button', { name: 'Abrir Fonte fictícia' }));
    await userEvent.click(screen.getByRole('button', { name: 'Entregar texto' }));
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(screen.getByLabelText('Descreva sua ideia')).toHaveValue('Ideia de p1');
    expect(create).not.toHaveBeenCalled();
  });
});

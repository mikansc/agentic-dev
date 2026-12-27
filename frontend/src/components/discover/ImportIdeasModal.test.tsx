import { screen } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { api } from '../../services/api';
import { emptyPipeline, makeNote, makeProject } from '../../test/factories';
import { renderWithProviders, setupUser, withProject } from '../../test/utils';
import { IdeaComposer } from './IdeaComposer';
import type { IdeaSource, IdeaSourceScreenProps } from './ideaSources';
import { ImportIdeasModal } from './ImportIdeasModal';

let user: ReturnType<typeof setupUser>;

beforeEach(() => {
  user = setupUser();
});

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
const notesCta = () => screen.getByRole('button', { name: 'Abrir Notas pessoais' });

function renderComposer({ sources }: { sources?: IdeaSource[] } = {}) {
  vi.spyOn(api, 'getPipeline').mockResolvedValue(emptyPipeline());
  return renderWithProviders(withProject(<IdeaComposer projectId="p1" sources={sources} />, makeProject()), {
    route: '/projects/p1/discover',
  });
}

beforeEach(() => {
  vi.restoreAllMocks();
});

describe('ImportIdeasModal', () => {
  it('lists the issues and notes sources with their calls to action by default', () => {
    renderWithProviders(<ImportIdeasModal projectId="p1" onClose={() => {}} onImport={() => {}} />);
    expect(screen.getByRole('dialog', { name: 'Importar ideias' })).toBeInTheDocument();
    expect(screen.getByText('Issues do repositório')).toBeInTheDocument();
    expect(screen.getByText('Notas pessoais')).toBeInTheDocument();
    expect(issuesCta()).toHaveTextContent('Abrir');
    expect(notesCta()).toHaveTextContent('Abrir');
  });

  it('opens the screen of the source and goes back to the list', async () => {
    renderWithProviders(<ImportIdeasModal projectId="p1" onClose={() => {}} onImport={() => {}} sources={[fake]} />);
    await user.click(screen.getByRole('button', { name: 'Abrir Fonte fictícia' }));
    expect(screen.getByRole('button', { name: 'Entregar texto' })).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Voltar' }));
    expect(screen.queryByRole('button', { name: 'Entregar texto' })).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Abrir Fonte fictícia' })).toBeInTheDocument();
  });
});

describe('Importar ideias in the composer', () => {
  it('opens the modal without submitting the form', async () => {
    const create = vi.spyOn(api, 'createIdea');
    renderComposer();
    await user.type(screen.getByLabelText('Descreva sua ideia'), 'Rascunho');
    const button = await importButton();
    expect(button).toHaveAttribute('type', 'button');
    await user.click(button);
    expect(screen.getByRole('dialog', { name: 'Importar ideias' })).toBeInTheDocument();
    expect(create).not.toHaveBeenCalled();
    expect(screen.getByLabelText('Descreva sua ideia')).toHaveValue('Rascunho');
  });

  it('lists issues without a discover agent', async () => {
    vi.spyOn(api, 'getProject').mockResolvedValue(makeProject());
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
          repository: 'acme/demo',
        },
      ],
      next_page: null,
      truncated: false,
    });
    renderComposer();
    expect(await screen.findByText(/Configurar em Propriedades/)).toBeInTheDocument();
    const button = await importButton();
    expect(button).toBeEnabled();
    await user.click(button);
    await user.click(issuesCta());
    expect(await screen.findByText('Exportar PDF')).toBeInTheDocument();
    expect(list).toHaveBeenCalledWith('p1', 1, { q: '', labels: [], order: 'desc' }, 'repo-1', expect.any(AbortSignal));
  });

  it('closes on the modal close button and keeps the text', async () => {
    renderComposer({ sources: [fake] });
    await user.type(screen.getByLabelText('Descreva sua ideia'), 'Rascunho');
    await user.click(await importButton());
    await user.click(screen.getByRole('button', { name: 'Fechar' }));
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(screen.getByLabelText('Descreva sua ideia')).toHaveValue('Rascunho');
  });

  it('receives the text of an injected source and closes the modal', async () => {
    const create = vi.spyOn(api, 'createIdea');
    renderComposer({ sources: [fake] });
    await user.click(await importButton());
    await user.click(screen.getByRole('button', { name: 'Abrir Fonte fictícia' }));
    await user.click(screen.getByRole('button', { name: 'Entregar texto' }));
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(screen.getByLabelText('Descreva sua ideia')).toHaveValue('Ideia de p1');
    expect(create).not.toHaveBeenCalled();
  });

  it('imports a personal note into the composer without submitting or archiving the note', async () => {
    const create = vi.spyOn(api, 'createIdea');
    const archive = vi.spyOn(api, 'archiveNote');
    vi.spyOn(api, 'listProjects').mockResolvedValue([makeProject({ id: 'p1', name: 'Demo' })]);
    const listNotes = vi.spyOn(api, 'listNotes').mockResolvedValue({
      items: [makeNote({ id: 'n1', project_id: 'p1', text: 'Ideia vinda das notas' })],
      next_offset: null,
    });

    renderComposer();
    await user.click(await importButton());
    await user.click(notesCta());

    expect(await screen.findByText('Ideia vinda das notas')).toBeInTheDocument();
    expect(listNotes).toHaveBeenCalledWith({
      status: 'active',
      project_id: 'p1',
      include_unassigned: true,
      offset: 0,
    });

    await user.click(screen.getByRole('button', { name: 'Importar' }));
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(screen.getByLabelText('Descreva sua ideia')).toHaveValue('Ideia vinda das notas');
    expect(create).not.toHaveBeenCalled();
    expect(archive).not.toHaveBeenCalled();
  });
});

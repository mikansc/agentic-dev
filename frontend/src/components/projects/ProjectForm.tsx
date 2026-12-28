import { useMutation, useQueryClient } from '@tanstack/react-query';
import { LayoutTemplate } from 'lucide-react';
import { useEffect, useState, type FormEvent } from 'react';
import { useNavigate } from 'react-router';
import { queryKeys } from '../../hooks/useWebSocket';
import { TEMPLATES_CREATE_LABEL, TEMPLATES_PATH } from '../../routes/paths';
import { api } from '../../services/api';
import { clearDraft, readDraft, writeDraft } from '../../services/preferences';
import { Button, ErrorText, InsetCard, Input, Label, Modal, Muted, Row, Stack, SwitchField, Text, TextArea } from '../ui';
import type { GitHubRepository, Project } from '../../types/api';
import { RepoPicker } from './RepoPicker';
import { repositoryErrorMessage } from './repositoryErrors';

const DRAFT_SCOPE = 'project-form';

interface DraftRepository {
  repo: GitHubRepository;
  alias: string;
  branch: string;
}

interface ProjectDraft {
  name: string;
  repositories: DraftRepository[];
  description: string;
  writeAdrs?: boolean;
}

export function ProjectForm({ onClose, onCreated }: { onClose: () => void; onCreated: (p: Project) => void }) {
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const draft = readDraft<ProjectDraft>(DRAFT_SCOPE);
  const [name, setName] = useState(draft?.name ?? '');
  const [repositories, setRepositories] = useState<DraftRepository[]>(() =>
    Array.isArray(draft?.repositories) ? draft.repositories : [],
  );
  const [description, setDescription] = useState(draft?.description ?? '');
  const [writeAdrs, setWriteAdrs] = useState(draft?.writeAdrs ?? true);
  // Keep the in-progress input across navigation and restore it on return (FR-021).
  useEffect(() => {
    writeDraft(DRAFT_SCOPE, { name, repositories, description, writeAdrs });
  }, [name, repositories, description, writeAdrs]);
  const create = useMutation({
    mutationFn: () =>
      api.createProject({
        name,
        description: description || undefined,
        write_adrs: writeAdrs,
        repositories: repositories.map((item) => ({
          repo_url: item.repo.html_url,
          alias: item.alias.trim() || undefined,
          default_branch: item.branch.trim(),
        })),
      }),
    onSuccess: (project) => {
      clearDraft(DRAFT_SCOPE);
      void queryClient.invalidateQueries({ queryKey: queryKeys.projects });
      onCreated(project);
    },
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    create.mutate();
  };
  // The effect above persists every edit, so leaving the modal keeps the draft (D6). While the
  // project is being created the shortcut is inert: `onSuccess` would navigate to the new project
  // after the user had already been taken to /templates.
  const openTemplates = () => {
    if (create.isPending) return;
    onClose();
    void navigate(TEMPLATES_PATH);
  };

  const pickRepositories = (picked: GitHubRepository[]) => {
    setRepositories((current) =>
      picked.map((repo) => {
        const previous = current.find((item) => item.repo.full_name === repo.full_name);
        return previous ? { ...previous, repo } : { repo, alias: '', branch: repo.default_branch };
      }),
    );
  };

  const updateRepository = (fullName: string, patch: Partial<Pick<DraftRepository, 'alias' | 'branch'>>) => {
    setRepositories((current) =>
      current.map((item) => (item.repo.full_name === fullName ? { ...item, ...patch } : item)),
    );
  };

  const invalid = repositories.length === 0 || repositories.some((item) => !item.branch.trim());

  return (
    <Modal title="Novo projeto" onClose={onClose}>
      <Stack as="form" $gap={3} onSubmit={submit}>
        <Label>
          Nome
          <Input value={name} onChange={(e) => setName(e.target.value)} required />
        </Label>
        <Label as="div">
          Repositórios GitHub
          <RepoPicker value={repositories.map((item) => item.repo)} onChange={pickRepositories} />
        </Label>
        {repositories.map((item) => (
          <InsetCard key={item.repo.full_name} $gap={2}>
            <Text $size="base" $weight={600}>
              {item.repo.full_name}
            </Text>
            <Row $gap={2} $wrap={false}>
              <Label>
                Rótulo de {item.repo.full_name}
                <Input
                  value={item.alias}
                  maxLength={200}
                  placeholder={item.repo.full_name}
                  onChange={(e) => updateRepository(item.repo.full_name, { alias: e.target.value })}
                />
              </Label>
              <Label>
                Branch base de {item.repo.full_name}
                <Input
                  value={item.branch}
                  $mono
                  required
                  onChange={(e) => updateRepository(item.repo.full_name, { branch: e.target.value })}
                />
              </Label>
            </Row>
          </InsetCard>
        ))}
        <Row $justify="space-between">
          <Muted>Precisa de um repositório novo?</Muted>
          <Button type="button" $variant="ghost" $size="sm" onClick={openTemplates} disabled={create.isPending}>
            <LayoutTemplate size={14} aria-hidden /> {TEMPLATES_CREATE_LABEL}
          </Button>
        </Row>
        <Label>
          Descrição
          <TextArea rows={3} $mono={false} value={description} onChange={(e) => setDescription(e.target.value)} />
        </Label>
        <SwitchField
          label="Gravar ADRs nos repositórios"
          description={
            <>
              Ligada, grava arquivos de ADR em todos os repositórios do projeto. Desligada, publica as ADRs em um
              comentário único no PR de cada repositório. Vale apenas para épicos ainda não aprovados; as ADRs seguem
              disponíveis em <strong>Ver ADR</strong> e no PR.
            </>
          }
          checked={writeAdrs}
          onChange={(e) => setWriteAdrs(e.target.checked)}
        />
        {create.error && <ErrorText role="alert">{repositoryErrorMessage(create.error)}</ErrorText>}
        <Row $justify="flex-end">
          <Button type="button" $variant="ghost" onClick={onClose}>
            Cancelar
          </Button>
          <Button type="submit" $variant="primary" disabled={create.isPending || invalid}>
            Criar projeto
          </Button>
        </Row>
      </Stack>
    </Modal>
  );
}

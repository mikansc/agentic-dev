import { useMutation, useQueryClient } from '@tanstack/react-query';
import { LayoutTemplate } from 'lucide-react';
import { useEffect, useState, type FormEvent } from 'react';
import { useNavigate } from 'react-router';
import { queryKeys } from '../../hooks/useWebSocket';
import { TEMPLATES_CREATE_LABEL, TEMPLATES_PATH } from '../../routes/paths';
import { api, errorCode, errorMessage } from '../../services/api';
import { clearDraft, readDraft, writeDraft } from '../../services/preferences';
import { Button, ErrorText, Input, Label, Modal, Muted, Row, Stack, TextArea } from '../ui';
import type { GitHubRepository, Project } from '../../types/api';
import { RepoPicker } from './RepoPicker';

const CREATE_ERRORS: Record<string, string> = {
  repo_access_denied: 'Você não tem acesso a este repositório no GitHub.',
  github_unavailable: 'Não foi possível falar com o GitHub agora. Tente de novo em instantes.',
  github_authorization_required: 'Reautorize o GitHub para criar o projeto.',
};

const DRAFT_SCOPE = 'project-form';

interface ProjectDraft {
  name: string;
  repo: GitHubRepository | null;
  branch: string;
  description: string;
}

export function ProjectForm({ onClose, onCreated }: { onClose: () => void; onCreated: (p: Project) => void }) {
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const draft = readDraft<ProjectDraft>(DRAFT_SCOPE);
  const [name, setName] = useState(draft?.name ?? '');
  const [repo, setRepo] = useState<GitHubRepository | null>(draft?.repo ?? null);
  const [branch, setBranch] = useState(draft?.branch ?? 'main');
  const [description, setDescription] = useState(draft?.description ?? '');
  // Keep the in-progress input across navigation and restore it on return (FR-021).
  useEffect(() => {
    writeDraft(DRAFT_SCOPE, { name, repo, branch, description });
  }, [name, repo, branch, description]);
  const create = useMutation({
    mutationFn: () =>
      api.createProject({
        name,
        repo_url: repo?.html_url ?? '',
        default_branch: branch,
        description: description || undefined,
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

  return (
    <Modal title="Novo projeto" onClose={onClose}>
      <Stack as="form" $gap={3} onSubmit={submit}>
        <Label>
          Nome
          <Input value={name} onChange={(e) => setName(e.target.value)} required />
        </Label>
        <Label as="div">
          Repositório GitHub {repo && <strong>{repo.full_name}</strong>}
          <RepoPicker
            value={repo}
            onChange={(picked) => {
              setRepo(picked);
              setBranch(picked.default_branch);
            }}
          />
        </Label>
        <Row $justify="space-between">
          <Muted>Precisa de um repositório novo?</Muted>
          <Button type="button" $variant="ghost" $size="sm" onClick={openTemplates} disabled={create.isPending}>
            <LayoutTemplate size={14} aria-hidden /> {TEMPLATES_CREATE_LABEL}
          </Button>
        </Row>
        <Label>
          Branch base
          <Input value={branch} $mono onChange={(e) => setBranch(e.target.value)} required />
        </Label>
        <Label>
          Descrição
          <TextArea rows={3} $mono={false} value={description} onChange={(e) => setDescription(e.target.value)} />
        </Label>
        {create.error && (
          <ErrorText role="alert">{CREATE_ERRORS[errorCode(create.error) ?? ''] ?? errorMessage(create.error)}</ErrorText>
        )}
        <Row $justify="flex-end">
          <Button type="button" $variant="ghost" onClick={onClose}>
            Cancelar
          </Button>
          <Button type="submit" $variant="primary" disabled={create.isPending || !repo}>
            Criar projeto
          </Button>
        </Row>
      </Stack>
    </Modal>
  );
}

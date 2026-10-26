import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useState, type FormEvent } from 'react';
import { queryKeys } from '../../hooks/useWebSocket';
import { api, errorCode, errorMessage } from '../../services/api';
import { Button, ErrorText, Input, Label, Row, TextArea } from '../../styles/ui';
import type { GitHubRepository, ProjectCreated } from '../../types/api';
import { Modal } from '../layout/Modal';
import { RepoPicker } from './RepoPicker';

const CREATE_ERRORS: Record<string, string> = {
  repo_access_denied: 'Você não tem acesso a este repositório no GitHub.',
  github_unavailable: 'Não foi possível falar com o GitHub agora. Tente de novo em instantes.',
  github_authorization_required: 'Reautorize o GitHub para criar o projeto.',
};

export function ProjectForm({ onClose, onCreated }: { onClose: () => void; onCreated: (p: ProjectCreated) => void }) {
  const queryClient = useQueryClient();
  const [name, setName] = useState('');
  const [repo, setRepo] = useState<GitHubRepository | null>(null);
  const [branch, setBranch] = useState('main');
  const [description, setDescription] = useState('');
  const create = useMutation({
    mutationFn: () =>
      api.createProject({
        name,
        repo_url: repo?.html_url ?? '',
        default_branch: branch,
        description: description || undefined,
      }),
    onSuccess: (project) => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.projects });
      onCreated(project);
    },
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    create.mutate();
  };

  return (
    <Modal title="Novo projeto" onClose={onClose}>
      <form onSubmit={submit} style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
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
        <Label>
          Branch base
          <Input value={branch} onChange={(e) => setBranch(e.target.value)} required />
        </Label>
        <Label>
          Descrição
          <TextArea rows={3} value={description} onChange={(e) => setDescription(e.target.value)} />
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
      </form>
    </Modal>
  );
}

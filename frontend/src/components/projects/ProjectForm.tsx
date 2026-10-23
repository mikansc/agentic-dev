import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useState, type FormEvent } from 'react';
import { queryKeys } from '../../hooks/useWebSocket';
import { api, errorMessage } from '../../services/api';
import { Button, ErrorText, Input, Label, Row, TextArea } from '../../styles/ui';
import type { ProjectCreated } from '../../types/api';
import { Modal } from '../layout/Modal';

export function ProjectForm({ onClose, onCreated }: { onClose: () => void; onCreated: (p: ProjectCreated) => void }) {
  const queryClient = useQueryClient();
  const [name, setName] = useState('');
  const [repoUrl, setRepoUrl] = useState('');
  const [branch, setBranch] = useState('main');
  const [description, setDescription] = useState('');
  const create = useMutation({
    mutationFn: () =>
      api.createProject({ name, repo_url: repoUrl, default_branch: branch, description: description || undefined }),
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
        <Label>
          Repositório GitHub
          <Input
            value={repoUrl}
            onChange={(e) => setRepoUrl(e.target.value)}
            placeholder="https://github.com/org/repo"
            required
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
        {create.error && <ErrorText role="alert">{errorMessage(create.error)}</ErrorText>}
        <Row $justify="flex-end">
          <Button type="button" $variant="ghost" onClick={onClose}>
            Cancelar
          </Button>
          <Button type="submit" $variant="primary" disabled={create.isPending}>
            Criar projeto
          </Button>
        </Row>
      </form>
    </Modal>
  );
}

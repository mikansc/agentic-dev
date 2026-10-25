import { useMutation, useQueryClient } from '@tanstack/react-query';
import { ExternalLink, Save } from 'lucide-react';
import { useId, useState, type FormEvent } from 'react';
import styled from 'styled-components';
import { queryKeys } from '../../hooks/useWebSocket';
import { api, errorMessage } from '../../services/api';
import { repoWebUrl } from '../../services/repoUrl';
import { Button, ErrorText, Input, Label, Muted, Panel, Row, TextArea } from '../../styles/ui';
import type { Project } from '../../types/api';

const NAME_MAX = 200;

const Form = styled.form`
  display: flex;
  flex-direction: column;
  gap: ${({ theme }) => theme.space(3)};
  max-width: 640px;
`;

const Field = styled.div`
  display: flex;
  flex-direction: column;
  gap: 4px;
`;

const RepoRow = styled.div`
  display: flex;
  gap: ${({ theme }) => theme.space(2)};
  > input { flex: 1; min-width: 0; color: ${({ theme }) => theme.colors.textMuted}; }
`;

const LinkButton = styled.a`
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  width: 36px;
  border-radius: ${({ theme }) => theme.radii.sm};
  border: 1px solid ${({ theme }) => theme.colors.border};
  background: ${({ theme }) => theme.colors.surfaceRaised};
  color: ${({ theme }) => theme.colors.textMuted};
  &:hover { border-color: ${({ theme }) => theme.colors.primary}; color: ${({ theme }) => theme.colors.text}; }
`;

function normalizeDescription(value: string): string | null {
  return value.trim() ? value : null;
}

function nameError(name: string): string | null {
  if (!name) return 'Informe o nome do projeto.';
  if (name.length > NAME_MAX) return `Use no máximo ${NAME_MAX} caracteres.`;
  return null;
}

interface Props {
  project: Project;
}

/** Edits the project name and description. Initialised once: runner status updates must not overwrite typing. */
export function ProjectSettingsForm({ project }: Props) {
  const queryClient = useQueryClient();
  const errorId = useId();
  const repoId = useId();
  const [saved, setSavedValues] = useState({ name: project.name, description: project.description ?? '' });
  const [name, setName] = useState(saved.name);
  const [description, setDescription] = useState(saved.description);
  const [touched, setTouched] = useState(false);
  const [justSaved, setJustSaved] = useState(false);

  const normalizedName = name.trim();
  const normalizedDescription = normalizeDescription(description);
  const error = nameError(normalizedName);
  const dirty = normalizedName !== saved.name || normalizedDescription !== normalizeDescription(saved.description);

  const save = useMutation({
    mutationFn: () => api.updateProject(project.id, { name: normalizedName, description: normalizedDescription }),
    onSuccess: (updated) => {
      queryClient.setQueryData(queryKeys.project(project.id), updated);
      queryClient.setQueryData<Project[]>(queryKeys.projects, (list) =>
        list?.map((p) => (p.id === updated.id ? updated : p)),
      );
      void queryClient.invalidateQueries({ queryKey: queryKeys.projects });
      const values = { name: updated.name, description: updated.description ?? '' };
      setSavedValues(values);
      setName(values.name);
      setDescription(values.description);
      setTouched(false);
      setJustSaved(true);
    },
  });

  const edited = () => {
    setJustSaved(false);
    save.reset();
  };

  const submit = (e: FormEvent) => {
    e.preventDefault();
    setTouched(true);
    if (dirty && !error && !save.isPending) save.mutate();
  };

  const discard = () => {
    setName(saved.name);
    setDescription(saved.description);
    setTouched(false);
    edited();
  };

  const showError = touched && error;

  return (
    <Panel>
      <Form onSubmit={submit} noValidate>
        <h2 style={{ margin: 0, fontSize: 16 }}>Configurações do projeto</h2>
        <Field>
          <Label>
            Nome
            <Input
              value={name}
              maxLength={NAME_MAX}
              aria-invalid={showError ? true : undefined}
              aria-describedby={showError ? errorId : undefined}
              onChange={(e) => {
                setName(e.target.value);
                setTouched(true);
                edited();
              }}
            />
          </Label>
          {showError && <ErrorText id={errorId}>{error}</ErrorText>}
        </Field>
        <Label>
          Descrição
          <TextArea
            rows={4}
            value={description}
            onChange={(e) => {
              setDescription(e.target.value);
              edited();
            }}
          />
        </Label>
        <Field>
          <Label htmlFor={repoId}>Repositório</Label>
          <RepoRow>
            {/* readOnly, not disabled: the URL stays focusable and copyable. */}
            <Input id={repoId} readOnly value={project.repo_url} />
            <LinkButton
              href={repoWebUrl(project.repo_url)}
              target="_blank"
              rel="noopener noreferrer"
              aria-label="Abrir repositório em nova aba"
              title="Abrir repositório em nova aba"
            >
              <ExternalLink size={16} aria-hidden />
            </LinkButton>
          </RepoRow>
        </Field>
        <Row>
          <Button type="submit" $variant="primary" disabled={!dirty || Boolean(error) || save.isPending}>
            <Save size={14} /> Salvar
          </Button>
          <Button type="button" $variant="ghost" disabled={!dirty || save.isPending} onClick={discard}>
            Descartar alterações
          </Button>
          <Muted role="status">{justSaved ? 'Alterações salvas' : ''}</Muted>
        </Row>
        {save.error && <ErrorText role="alert">{errorMessage(save.error)}</ErrorText>}
      </Form>
    </Panel>
  );
}

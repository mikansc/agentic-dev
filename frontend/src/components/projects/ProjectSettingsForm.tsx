import { useMutation, useQueryClient } from '@tanstack/react-query';
import { Save } from 'lucide-react';
import { useId, useState, type FormEvent } from 'react';
import { queryKeys } from '../../hooks/useWebSocket';
import { api, errorMessage } from '../../services/api';
import {
  Button,
  ErrorText,
  Input,
  Label,
  Muted,
  Panel,
  Row,
  SectionHeader,
  Stack,
  TextArea,
} from '../ui';
import type { Project, ProjectUpdate } from '../../types/api';
import { ProjectMachines } from './ProjectMachines';
import { ProjectRepositories } from './ProjectRepositories';

const NAME_MAX = 200;

function normalizeDescription(value: string): string | null {
  return value.trim() ? value : null;
}

function nameError(name: string): string | null {
  if (!name) return 'Informe o nome do projeto.';
  if (name.length > NAME_MAX) return `Use no máximo ${NAME_MAX} caracteres.`;
  return null;
}

interface Saved {
  name: string;
  description: string;
}

function savedOf(project: Project): Saved {
  return {
    name: project.name,
    description: project.description ?? '',
  };
}

interface Props {
  project: Project;
}

/**
 * Project properties: general name/description, repository links and runner machine clones.
 * Initialised once: runner status updates must not overwrite typing.
 */
export function ProjectSettingsForm({ project }: Props) {
  const queryClient = useQueryClient();
  const errorId = useId();
  const [saved, setSavedValues] = useState<Saved>(() => savedOf(project));
  const [name, setName] = useState(saved.name);
  const [description, setDescription] = useState(saved.description);
  const [touched, setTouched] = useState(false);
  const [justSaved, setJustSaved] = useState(false);

  const normalizedName = name.trim();
  const normalizedDescription = normalizeDescription(description);
  const error = nameError(normalizedName);
  const dirty =
    normalizedName !== saved.name || normalizedDescription !== normalizeDescription(saved.description);
  const invalid = Boolean(error);

  const save = useMutation({
    mutationFn: () => {
      const body: ProjectUpdate = { name: normalizedName, description: normalizedDescription };
      return api.updateProject(project.id, body);
    },
    onSuccess: (updated) => {
      queryClient.setQueryData(queryKeys.project(project.id), updated);
      queryClient.setQueryData<Project[]>(queryKeys.projects, (list) =>
        list?.map((p) => (p.id === updated.id ? updated : p)),
      );
      void queryClient.invalidateQueries({ queryKey: queryKeys.projects });
      const values = savedOf(updated);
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
    if (dirty && !invalid && !save.isPending) save.mutate();
  };

  const discard = () => {
    setName(saved.name);
    setDescription(saved.description);
    setTouched(false);
    edited();
  };

  const showError = touched && error;
  const generalError = save.error ? errorMessage(save.error) : null;

  return (
    <Panel>
      <Stack as="form" $gap={3} $maxWidth={640} onSubmit={submit} noValidate>
        <SectionHeader title="Configurações do projeto" />
        <Stack $gap={1}>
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
        </Stack>
        <Label>
          Descrição
          <TextArea
            rows={4}
            $mono={false}
            value={description}
            onChange={(e) => {
              setDescription(e.target.value);
              edited();
            }}
          />
        </Label>
        <Row>
          <Button type="submit" $variant="primary" disabled={!dirty || invalid || save.isPending}>
            <Save size={14} /> Salvar
          </Button>
          <Button type="button" $variant="ghost" disabled={!dirty || save.isPending} onClick={discard}>
            Descartar alterações
          </Button>
          <Muted role="status">{justSaved ? 'Alterações salvas' : ''}</Muted>
        </Row>
        {generalError && <ErrorText role="alert">{generalError}</ErrorText>}
      </Stack>
      <ProjectRepositories project={project} />
      <ProjectMachines project={project} />
    </Panel>
  );
}

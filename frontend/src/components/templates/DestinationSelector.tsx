import { errorMessage } from '../../services/api';
import type { Project } from '../../types/api';
import {
  Button,
  ErrorText,
  Label,
  LoadingState,
  Muted,
  Row,
  SectionHeader,
  SegmentedControl,
  Select,
  Stack,
} from '../ui';

export type TemplateDestination = 'new' | 'existing';

const DESTINATION_OPTIONS = [
  { value: 'new', label: 'Novo projeto' },
  { value: 'existing', label: 'Projeto existente' },
] as const;

interface Props {
  destination: TemplateDestination;
  targetProjectId: string;
  projects: Project[] | undefined;
  projectsPending: boolean;
  projectsError: unknown;
  projectsFetching: boolean;
  projectError?: string;
  onDestinationChange: (next: TemplateDestination) => void;
  onTargetProjectChange: (projectId: string) => void;
  onRetryProjects: () => void;
}

/** Chooses whether the template creates a new project or links to an existing one (RF-03, D16). */
export function DestinationSelector({
  destination,
  targetProjectId,
  projects,
  projectsPending,
  projectsError,
  projectsFetching,
  projectError,
  onDestinationChange,
  onTargetProjectChange,
  onRetryProjects,
}: Props) {
  return (
    <Stack $gap={2}>
      <SectionHeader
        title="Destino"
        description="Crie um projeto novo com este repositório ou adicione-o a um projeto já cadastrado."
      />
      <Row>
        <SegmentedControl
          aria-label="Destino"
          options={DESTINATION_OPTIONS}
          value={destination}
          onChange={(value) => onDestinationChange(value as TemplateDestination)}
        />
      </Row>
      {destination === 'existing' && (
        <>
          {projectsPending && <LoadingState label="Carregando projetos…" />}
          {Boolean(projectsError) && (
            <Row>
              <ErrorText role="alert">{errorMessage(projectsError)}</ErrorText>
              <Button
                type="button"
                aria-label="Tentar de novo — recarregar projetos"
                disabled={projectsFetching}
                onClick={onRetryProjects}
              >
                Tentar de novo
              </Button>
            </Row>
          )}
          {projects && projects.length === 0 && (
            <Muted>Nenhum projeto cadastrado. Escolha &quot;Novo projeto&quot; para criar o primeiro.</Muted>
          )}
          {projects && projects.length > 0 && (
            <Stack $gap={1}>
              <Label htmlFor="template-target-project">Projeto existente *</Label>
              <Select
                id="template-target-project"
                value={targetProjectId}
                aria-required="true"
                onChange={(event) => onTargetProjectChange(event.target.value)}
              >
                <option value="">Selecione um projeto</option>
                {projects.map((project) => (
                  <option key={project.id} value={project.id}>
                    {project.name}
                  </option>
                ))}
              </Select>
              {projectError && <ErrorText role="alert">{projectError}</ErrorText>}
            </Stack>
          )}
        </>
      )}
    </Stack>
  );
}

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect, useEffectEvent, useState, type FormEvent } from 'react';
import { useNavigate } from 'react-router';
import { useGitHubRepoOptions } from '../../hooks/useGitHubOwners';
import { queryKeys } from '../../hooks/useWebSocket';
import { projectPath, projectSettingsPath } from '../../routes/paths';
import { api, errorCode, errorField, errorMessage } from '../../services/api';
import type {
  GitHubOwnerList,
  GitHubRepository,
  ProjectFromTemplateCreate,
  ProjectRepositoryFromTemplateCreate,
  ProvisioningWarning,
  RepoTemplate,
  TemplateParameterSpec,
} from '../../types/api';
import { Button, EmptyState, Row, SectionHeader, Stack, SwitchField } from '../ui';
import { CreationError } from './CreationError';
import { CreationWarnings } from './CreationWarnings';
import { DestinationSelector, type TemplateDestination } from './DestinationSelector';
import { ExistingRepositoryConflict } from './ExistingRepositoryConflict';
import { OwnerSelector } from './OwnerSelector';
import { defaultTemplate, TemplateCatalog } from './TemplateCatalog';
import {
  defaultParameterValues,
  parameterPayload,
  TemplateParameters,
  type TemplateParameterValues,
} from './TemplateParameters';
import { RepositoryFields } from './RepositoryFields';

const REPO_NAME_PATTERN = /^[A-Za-z0-9_.-]+$/;

/** Stable fallback so the effect dependency does not change on every render without a template. */
const EMPTY_PARAMETERS: TemplateParameterSpec[] = [];

function validateRepoName(value: string): string | undefined {
  const name = value.trim();
  if (!name) return 'Informe o nome do repositório.';
  if (!REPO_NAME_PATTERN.test(name) || name === '.' || name === '..') {
    return 'Use apenas letras, números, ponto, hífen e sublinhado.';
  }
  return undefined;
}

/** 409 state: the detail shown to the user and the repository the token can see, when any (D18). */
interface RepoConflict {
  detail: string;
  existingRepo: GitHubRepository | null;
}

interface CreatedWithWarnings {
  destination: TemplateDestination;
  projectId: string;
  projectName: string;
  repositoryFullName: string;
  warnings: ProvisioningWarning[];
}

interface Props {
  templates: RepoTemplate[];
  owners: GitHubOwnerList;
}

/** The "Criar projeto" tab: catalog, destination, owner, repository fields and dynamic parameters. */
export function TemplateCreateForm({ templates, owners }: Props) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const repoOptions = useGitHubRepoOptions();
  const [selectedTemplateId, setSelectedTemplateId] = useState<string | null>(null);
  const [destination, setDestination] = useState<TemplateDestination>('new');
  const [targetProjectId, setTargetProjectId] = useState('');
  const [owner, setOwner] = useState<string | null>(null);
  const [repoName, setRepoName] = useState('');
  const [projectName, setProjectName] = useState('');
  const [alias, setAlias] = useState('');
  const [description, setDescription] = useState('');
  const [gitignore, setGitignore] = useState('');
  const [license, setLicense] = useState('');
  const [writeAdrs, setWriteAdrs] = useState(true);
  const [parameterValues, setParameterValues] = useState<TemplateParameterValues>({});
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [created, setCreated] = useState<CreatedWithWarnings | null>(null);
  const [conflict, setConflict] = useState<RepoConflict | null>(null);

  const projectsQuery = useQuery({
    queryKey: queryKeys.projects,
    queryFn: api.listProjects,
    enabled: destination === 'existing',
    retry: false,
  });
  const selectedProject = projectsQuery.data?.find((project) => project.id === targetProjectId);

  const selectedTemplate =
    templates.find((template) => template.id === selectedTemplateId) ?? defaultTemplate(templates);
  const parameters = selectedTemplate?.definition.parameters ?? EMPTY_PARAMETERS;

  // Switching templates — or receiving a refetched definition with the same id — replaces the
  // parameter values with the current defaults (D13, D15). The key tracks content, not identity,
  // so a recreated array with the same definition keeps the typed values.
  const templateVersion = selectedTemplate?.updated_at;
  const resetKey = `${selectedTemplate?.id ?? ''}:${templateVersion ?? ''}:${JSON.stringify(parameters)}`;
  const resetParameterValues = useEffectEvent(() => {
    setParameterValues(defaultParameterValues(parameters));
    setErrors({});
  });
  useEffect(() => {
    resetParameterValues();
  }, [resetKey]);

  const handleConflictError = (error: unknown) => {
    if (errorCode(error) !== 'repo_already_exists') return;
    // The form keeps every value; only the conflict state is added (D18).
    setConflict({
      detail: errorMessage(error),
      existingRepo: errorField<GitHubRepository>(error, 'existing_repo') ?? null,
    });
  };

  const create = useMutation({
    mutationFn: (body: ProjectFromTemplateCreate) => api.createProjectFromTemplate(body),
    onSuccess: (result) => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.projects });
      if (result.warnings.length === 0) {
        void navigate(projectPath(result.project.id));
      } else {
        // Warnings must be read before the redirect, so the user opens the project explicitly (D17).
        setCreated({
          destination: 'new',
          projectId: result.project.id,
          projectName: result.project.name,
          repositoryFullName: result.repository.full_name,
          warnings: result.warnings,
        });
      }
    },
    onError: handleConflictError,
  });

  const createInProject = useMutation({
    mutationFn: ({ projectId, body }: { projectId: string; body: ProjectRepositoryFromTemplateCreate }) =>
      api.createProjectRepositoryFromTemplate(projectId, body),
    onSuccess: (result, variables) => {
      const projectId = variables.projectId;
      void queryClient.invalidateQueries({ queryKey: queryKeys.projects });
      void queryClient.invalidateQueries({ queryKey: queryKeys.project(projectId) });
      void queryClient.invalidateQueries({ queryKey: queryKeys.repositoryAccess(projectId) });
      if (result.warnings.length === 0) {
        void navigate(projectSettingsPath(projectId));
      } else {
        setCreated({
          destination: 'existing',
          projectId,
          projectName: selectedProject?.name ?? projectId,
          repositoryFullName: result.github.full_name,
          warnings: result.warnings,
        });
      }
    },
    onError: handleConflictError,
  });

  const linkExisting = useMutation({
    mutationFn: async (repository: GitHubRepository) => {
      if (destination === 'existing') {
        await api.addProjectRepository(targetProjectId, {
          repo_url: repository.html_url,
          alias: alias.trim() || undefined,
          default_branch: repository.default_branch,
        });
        return { projectId: targetProjectId, targetDestination: 'existing' as const };
      }
      const project = await api.createProject({
        name:
          projectName.trim() ||
          repoName.trim() ||
          repository.full_name.split('/').pop() ||
          repository.full_name,
        description: description.trim() || undefined,
        write_adrs: writeAdrs,
        repositories: [{ repo_url: repository.html_url, default_branch: repository.default_branch }],
      });
      return { projectId: project.id, targetDestination: 'new' as const };
    },
    onSuccess: ({ projectId, targetDestination }) => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.projects });
      if (targetDestination === 'existing') {
        void queryClient.invalidateQueries({ queryKey: queryKeys.project(projectId) });
        void queryClient.invalidateQueries({ queryKey: queryKeys.repositoryAccess(projectId) });
        void navigate(projectSettingsPath(projectId));
      } else {
        void navigate(projectPath(projectId));
      }
    },
  });

  function changeParameter(name: string, value: string | boolean) {
    setParameterValues((current) => ({ ...current, [name]: value }));
  }

  /**
   * Editing destination, target project, alias, owner or repository name discards the previous 409
   * and resets any stale mutation error so it never renders again once the user edits the form (D10).
   */
  function clearTransientErrors() {
    if (conflict) setConflict(null);
    if (create.error) create.reset();
    if (createInProject.error) createInProject.reset();
    if (linkExisting.error) linkExisting.reset();
  }

  function changeDestination(next: TemplateDestination) {
    setDestination(next);
    setErrors((current) => {
      if (!current.targetProject && !current.alias) return current;
      const updated = { ...current };
      delete updated.targetProject;
      delete updated.alias;
      return updated;
    });
    clearTransientErrors();
  }

  function changeTargetProject(nextId: string) {
    setTargetProjectId(nextId);
    setErrors((current) => {
      if (!current.targetProject) return current;
      const updated = { ...current };
      delete updated.targetProject;
      return updated;
    });
    clearTransientErrors();
  }

  function changeAlias(value: string) {
    setAlias(value);
    setErrors((current) => {
      if (!current.alias) return current;
      const updated = { ...current };
      delete updated.alias;
      return updated;
    });
    clearTransientErrors();
  }

  function changeOwner(next: string | null) {
    setOwner(next);
    clearTransientErrors();
  }

  function changeRepoName(value: string) {
    setRepoName(value);
    clearTransientErrors();
  }

  function linkRepository() {
    if (conflict?.existingRepo) linkExisting.mutate(conflict.existingRepo);
  }

  function validate(): Record<string, string> {
    const next: Record<string, string> = {};
    if (destination === 'existing') {
      if (!targetProjectId) next.targetProject = 'Selecione um projeto existente.';
      if (alias.trim().length > 200) next.alias = 'O rótulo deve ter no máximo 200 caracteres.';
    }
    const repoNameError = validateRepoName(repoName);
    if (repoNameError) next.repoName = repoNameError;
    for (const parameter of parameters) {
      if (!parameter.required || parameter.type === 'boolean') continue;
      const value = parameterValues[parameter.name];
      if (typeof value !== 'string' || !value.trim()) {
        next[parameter.name] = 'Campo obrigatório.';
      }
    }
    return next;
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!selectedTemplate) return;
    const nextErrors = validate();
    setErrors(nextErrors);
    if (Object.keys(nextErrors).length > 0) return;

    // A new attempt discards the previous conflict and stale errors before the API answers again.
    setConflict(null);
    if (create.error) create.reset();
    if (createInProject.error) createInProject.reset();
    if (linkExisting.error) linkExisting.reset();

    if (destination === 'existing') {
      const payload: ProjectRepositoryFromTemplateCreate = {
        template_id: selectedTemplate.id,
        repo_name: repoName.trim(),
        parameters: parameterPayload(parameters, parameterValues),
        ...(owner ? { owner } : {}),
        ...(alias.trim() ? { alias: alias.trim() } : {}),
        ...(description.trim() ? { description: description.trim() } : {}),
        ...(gitignore ? { gitignore_template: gitignore } : {}),
        ...(license ? { license_template: license } : {}),
      };
      createInProject.mutate({ projectId: targetProjectId, body: payload });
      return;
    }

    const payload: ProjectFromTemplateCreate = {
      template_id: selectedTemplate.id,
      repo_name: repoName.trim(),
      parameters: parameterPayload(parameters, parameterValues),
      write_adrs: writeAdrs,
      ...(owner ? { owner } : {}),
      ...(projectName.trim() ? { project_name: projectName.trim() } : {}),
      ...(description.trim() ? { description: description.trim() } : {}),
      ...(gitignore ? { gitignore_template: gitignore } : {}),
      ...(license ? { license_template: license } : {}),
    };
    create.mutate(payload);
  }

  if (created) {
    return (
      <CreationWarnings
        destination={created.destination}
        repositoryFullName={created.repositoryFullName}
        projectName={created.projectName}
        warnings={created.warnings}
        onOpenProject={() =>
          void navigate(
            created.destination === 'existing'
              ? projectSettingsPath(created.projectId)
              : projectPath(created.projectId),
          )
        }
      />
    );
  }

  if (!selectedTemplate) {
    return <EmptyState title="Nenhum template disponível." description="Cadastre um template para criar projetos." />;
  }

  const activeError = destination === 'existing' ? createInProject.error : create.error;
  const submitting = create.isPending || createInProject.isPending;

  return (
    <Stack as="form" $gap={4} onSubmit={submit}>
      <Stack $gap={2}>
        <SectionHeader
          title="Template"
          description="O template define os arquivos iniciais do repositório e os campos do projeto."
        />
        <TemplateCatalog
          templates={templates}
          selectedId={selectedTemplate.id}
          onSelect={setSelectedTemplateId}
        />
      </Stack>
      <DestinationSelector
        destination={destination}
        targetProjectId={targetProjectId}
        projects={projectsQuery.data}
        projectsPending={projectsQuery.isPending}
        projectsError={projectsQuery.error}
        projectsFetching={projectsQuery.isFetching}
        projectError={errors.targetProject}
        onDestinationChange={changeDestination}
        onTargetProjectChange={changeTargetProject}
        onRetryProjects={() => void projectsQuery.refetch()}
      />
      <OwnerSelector owners={owners} value={owner} onChange={changeOwner} />
      <Stack $gap={2}>
        <SectionHeader title="Repositório" description="O nome precisa ser único para o dono escolhido." />
        <RepositoryFields
          destination={destination}
          repoName={repoName}
          projectName={projectName}
          alias={alias}
          description={description}
          gitignore={gitignore}
          license={license}
          repoNameError={errors.repoName}
          aliasError={errors.alias}
          options={repoOptions.data}
          optionsError={Boolean(repoOptions.error)}
          optionsRefetching={repoOptions.isFetching}
          onRetryOptions={() => void repoOptions.refetch()}
          onRepoNameChange={changeRepoName}
          onProjectNameChange={setProjectName}
          onAliasChange={changeAlias}
          onDescriptionChange={setDescription}
          onGitignoreChange={setGitignore}
          onLicenseChange={setLicense}
        />
        {destination === 'new' && (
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
        )}
      </Stack>
      <Stack $gap={2}>
        <SectionHeader title="Parâmetros do template" />
        <TemplateParameters
          parameters={parameters}
          values={parameterValues}
          errors={errors}
          onChange={changeParameter}
        />
      </Stack>
      {conflict ? (
        <>
          <ExistingRepositoryConflict
            detail={conflict.detail}
            existingRepo={conflict.existingRepo}
            linking={linkExisting.isPending}
            onLink={linkRepository}
          />
          {linkExisting.error && (
            <CreationError
              error={linkExisting.error}
              ownersInstallUrl={owners.install_url}
              destination={destination}
            />
          )}
        </>
      ) : (
        Boolean(activeError) &&
        errorCode(activeError) !== 'repo_already_exists' && (
          <CreationError
            error={activeError}
            ownersInstallUrl={owners.install_url}
            destination={destination}
          />
        )
      )}
      <Row $justify="flex-end">
        <Button type="submit" $variant="primary" disabled={submitting}>
          {destination === 'existing' ? 'Criar e vincular repositório' : 'Criar projeto'}
        </Button>
      </Row>
    </Stack>
  );
}

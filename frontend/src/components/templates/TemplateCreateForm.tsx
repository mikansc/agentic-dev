import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useEffect, useEffectEvent, useState, type FormEvent } from 'react';
import { useNavigate } from 'react-router';
import { useGitHubRepoOptions } from '../../hooks/useGitHubOwners';
import { queryKeys } from '../../hooks/useWebSocket';
import { projectPath } from '../../routes/paths';
import { api, errorCode, errorField, errorMessage } from '../../services/api';
import type {
  GitHubOwnerList,
  GitHubRepository,
  ProjectFromTemplateCreate,
  ProjectFromTemplateResult,
  RepoTemplate,
  TemplateParameterSpec,
} from '../../types/api';
import { Button, EmptyState, Row, SectionHeader, Stack } from '../ui';
import { CreationError } from './CreationError';
import { CreationWarnings } from './CreationWarnings';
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

interface Props {
  templates: RepoTemplate[];
  owners: GitHubOwnerList;
}

/** The "Criar projeto" tab: catalog, owner, repository fields and the template's dynamic parameters. */
export function TemplateCreateForm({ templates, owners }: Props) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const repoOptions = useGitHubRepoOptions();
  const [selectedTemplateId, setSelectedTemplateId] = useState<string | null>(null);
  const [owner, setOwner] = useState<string | null>(null);
  const [repoName, setRepoName] = useState('');
  const [projectName, setProjectName] = useState('');
  const [description, setDescription] = useState('');
  const [gitignore, setGitignore] = useState('');
  const [license, setLicense] = useState('');
  const [parameterValues, setParameterValues] = useState<TemplateParameterValues>({});
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [created, setCreated] = useState<ProjectFromTemplateResult | null>(null);
  const [conflict, setConflict] = useState<RepoConflict | null>(null);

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

  const create = useMutation({
    mutationFn: (body: ProjectFromTemplateCreate) => api.createProjectFromTemplate(body),
    onSuccess: (result) => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.projects });
      if (result.warnings.length === 0) {
        void navigate(projectPath(result.project.id));
      } else {
        // Warnings must be read before the redirect, so the user opens the project explicitly (D17).
        setCreated(result);
      }
    },
    onError: (error) => {
      if (errorCode(error) !== 'repo_already_exists') return;
      // The form keeps every value; only the conflict state is added (D18).
      setConflict({
        detail: errorMessage(error),
        existingRepo: errorField<GitHubRepository>(error, 'existing_repo') ?? null,
      });
    },
  });

  const linkExisting = useMutation({
    mutationFn: (repository: GitHubRepository) =>
      api.createProject({
        name:
          projectName.trim() ||
          repoName.trim() ||
          repository.full_name.split('/').pop() ||
          repository.full_name,
        description: description.trim() || undefined,
        repositories: [{ repo_url: repository.html_url, default_branch: repository.default_branch }],
      }),
    onSuccess: (project) => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.projects });
      void navigate(projectPath(project.id));
    },
  });

  function changeParameter(name: string, value: string | boolean) {
    setParameterValues((current) => ({ ...current, [name]: value }));
  }

  /**
   * Editing the owner or repository name discards the previous 409.
   *
   * The mutation error must be reset as well: otherwise the stale
   * `repo_already_exists` would render again as a generic creation error once
   * the conflict banner is gone (D10).
   */
  function clearConflict() {
    if (!conflict) return;
    setConflict(null);
    if (create.error) create.reset();
    if (linkExisting.error) linkExisting.reset();
  }

  function changeOwner(next: string | null) {
    setOwner(next);
    clearConflict();
  }

  function changeRepoName(value: string) {
    setRepoName(value);
    clearConflict();
  }

  function linkRepository() {
    if (conflict?.existingRepo) linkExisting.mutate(conflict.existingRepo);
  }

  function validate(): Record<string, string> {
    const next: Record<string, string> = {};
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

    // A new attempt discards the previous conflict before the API answers again.
    setConflict(null);
    linkExisting.reset();

    const payload: ProjectFromTemplateCreate = {
      template_id: selectedTemplate.id,
      repo_name: repoName.trim(),
      parameters: parameterPayload(parameters, parameterValues),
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
        result={created}
        onOpenProject={() => void navigate(projectPath(created.project.id))}
      />
    );
  }

  if (!selectedTemplate) {
    return <EmptyState title="Nenhum template disponível." description="Cadastre um template para criar projetos." />;
  }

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
      <OwnerSelector owners={owners} value={owner} onChange={changeOwner} />
      <Stack $gap={2}>
        <SectionHeader title="Repositório" description="O nome precisa ser único para o dono escolhido." />
        <RepositoryFields
          repoName={repoName}
          projectName={projectName}
          description={description}
          gitignore={gitignore}
          license={license}
          repoNameError={errors.repoName}
          options={repoOptions.data}
          optionsError={Boolean(repoOptions.error)}
          optionsRefetching={repoOptions.isFetching}
          onRetryOptions={() => void repoOptions.refetch()}
          onRepoNameChange={changeRepoName}
          onProjectNameChange={setProjectName}
          onDescriptionChange={setDescription}
          onGitignoreChange={setGitignore}
          onLicenseChange={setLicense}
        />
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
            <CreationError error={linkExisting.error} ownersInstallUrl={owners.install_url} />
          )}
        </>
      ) : (
        create.error &&
        errorCode(create.error) !== 'repo_already_exists' && (
          <CreationError error={create.error} ownersInstallUrl={owners.install_url} />
        )
      )}
      <Row $justify="flex-end">
        <Button type="submit" $variant="primary" disabled={create.isPending}>
          Criar projeto
        </Button>
      </Row>
    </Stack>
  );
}

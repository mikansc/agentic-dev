import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { AxiosError } from 'axios';
import { ExternalLink, Pencil, Plus, Save } from 'lucide-react';
import { useId, useState, type FormEvent } from 'react';
import { queryKeys } from '../../hooks/useWebSocket';
import { api, errorCode, errorField, type ApiErrorBody } from '../../services/api';
import { repoWebUrl } from '../../services/repoUrl';
import {
  Button,
  ConfirmDialog,
  DividedSection,
  ErrorText,
  IconLink,
  InlineCode,
  InsetCard,
  Input,
  Label,
  Muted,
  Modal,
  PlainList,
  Row,
  SectionHeader,
  Stack,
  Text,
  TextArea,
} from '../ui';
import type {
  GitHubRepository,
  Project,
  ProjectRepository,
  ProjectRepositoryUpdate,
  RepositoryUnlinkBlockers,
} from '../../types/api';
import { RepoPicker } from './RepoPicker';
import { repositoryErrorMessage } from './repositoryErrors';

const SETUP_MAX = 2000;
const SETUP_PLACEHOLDER = 'npm ci && cp "$AGENTIC_ORIGIN_REPO/.env" .';
const ALIAS_MAX = 200;
const ADR_MAX = 200;

type RepositoryField = 'alias' | 'default_branch' | 'worktree_setup_command' | 'adr_dir';

/** Messages of a 422 keyed by the repository field in their `loc`. */
function fieldErrorsOf(error: unknown): Partial<Record<RepositoryField, string>> | null {
  if (!(error instanceof AxiosError) || error.response?.status !== 422) return null;
  const detail = (error.response.data as ApiErrorBody | undefined)?.detail;
  if (!Array.isArray(detail)) return null;
  const errors: Partial<Record<RepositoryField, string>> = {};
  for (const item of detail as { loc?: unknown[]; msg: string }[]) {
    const field = item.loc?.[1];
    if (
      field === 'alias' ||
      field === 'default_branch' ||
      field === 'worktree_setup_command' ||
      field === 'adr_dir'
    ) {
      errors[field] ??= item.msg;
    }
  }
  return Object.keys(errors).length ? errors : null;
}

/** Replaces the repository links of the project in both project caches. */
function updateProjectRepositories(
  queryClient: ReturnType<typeof useQueryClient>,
  project: Project,
  update: (repositories: ProjectRepository[]) => ProjectRepository[],
): void {
  queryClient.setQueryData<Project>(queryKeys.project(project.id), (old) => {
    const base = old ?? project;
    return { ...base, repositories: update(base.repositories) };
  });
  queryClient.setQueryData<Project[]>(queryKeys.projects, (list) =>
    list?.map((item) => (item.id === project.id ? { ...item, repositories: update(item.repositories) } : item)),
  );
}

interface RepositoryFormProps {
  project: Project;
  /** Link being edited; null creates a new link. */
  link: ProjectRepository | null;
  onClose: () => void;
  onSaved: (link: ProjectRepository) => void;
}

function RepositoryFormModal({ project, link, onClose, onSaved }: RepositoryFormProps) {
  const setupErrorId = useId();
  const adrErrorId = useId();
  const [selected, setSelected] = useState<GitHubRepository[]>([]);
  const [alias, setAlias] = useState(link?.alias ?? '');
  const [branch, setBranch] = useState(link?.default_branch ?? 'main');
  const [setupCommand, setSetupCommand] = useState(link?.worktree_setup_command ?? '');
  const [adrDir, setAdrDir] = useState(link?.adr_dir ?? 'docs/adr');
  const [touched, setTouched] = useState(false);

  const save = useMutation({
    mutationFn: () => {
      const values = {
        alias: alias.trim() || null,
        default_branch: branch.trim(),
        worktree_setup_command: setupCommand.trim() || null,
        adr_dir: adrDir.trim(),
      };
      if (link) {
        const body: ProjectRepositoryUpdate = values;
        return api.updateProjectRepository(project.id, link.id, body);
      }
      const repo = selected[0];
      if (!repo) return Promise.reject(new Error('Escolha um repositório.'));
      return api.addProjectRepository(project.id, { repo_url: repo.html_url, ...values });
    },
    onSuccess: (saved) => {
      onSaved(saved);
      onClose();
    },
  });

  const clearServerError = () => {
    if (save.error && !save.isPending) save.reset();
  };
  const serverErrors = fieldErrorsOf(save.error) ?? {};
  const branchMessage = (branch.trim() ? null : 'Informe a branch base.') ?? serverErrors.default_branch;
  const adrMessage = (adrDir.trim() ? null : 'Informe o diretório.') ?? serverErrors.adr_dir;
  const setupMessage =
    (setupCommand.length > SETUP_MAX ? `Use no máximo ${SETUP_MAX} caracteres.` : null) ??
    serverErrors.worktree_setup_command;
  const aliasMessage =
    (alias.length > ALIAS_MAX ? `Use no máximo ${ALIAS_MAX} caracteres.` : null) ?? serverErrors.alias;
  const invalid =
    Boolean(branchMessage || adrMessage || setupMessage || aliasMessage) ||
    (!link && selected.length === 0) ||
    setupCommand.length > SETUP_MAX ||
    alias.length > ALIAS_MAX;
  const fieldError = Boolean(fieldErrorsOf(save.error));
  const generalError = save.error && !fieldError ? repositoryErrorMessage(save.error) : null;

  const submit = (event: FormEvent) => {
    event.preventDefault();
    setTouched(true);
    if (!invalid && !save.isPending) save.mutate();
  };

  return (
    <Modal title={link ? 'Editar repositório' : 'Adicionar repositório'} onClose={onClose} $size="md">
      <Stack as="form" $gap={3} onSubmit={submit} noValidate>
        {link ? (
          <Stack $gap={1}>
            <Label>
              Repositório
              <Input readOnly $mono value={link.repo_url} />
            </Label>
            <Muted>A URL do repositório não pode ser alterada. Para trocar, desvincule e inclua outro.</Muted>
          </Stack>
        ) : (
          <Label as="div">
            Repositório GitHub {selected[0] && <strong>{selected[0].full_name}</strong>}
            <RepoPicker
              multiple={false}
              value={selected}
              onChange={(repos) => {
                clearServerError();
                setSelected(repos);
                if (repos[0]) setBranch(repos[0].default_branch);
              }}
            />
          </Label>
        )}
        <Stack $gap={1}>
          <Label>
            Rótulo
            <Input
              value={alias}
              maxLength={ALIAS_MAX}
              placeholder="ex.: api"
              aria-invalid={touched && aliasMessage ? true : undefined}
              onChange={(event) => {
                clearServerError();
                setAlias(event.target.value);
              }}
            />
          </Label>
          {touched && aliasMessage && <ErrorText>{aliasMessage}</ErrorText>}
          <Muted>Nome curto para identificar o repositório no projeto. Em branco, usa owner/repo.</Muted>
        </Stack>
        <Stack $gap={1}>
          <Label>
            Branch base
            <Input
              value={branch}
              $mono
              required
              aria-invalid={touched && branchMessage ? true : undefined}
              onChange={(event) => {
                clearServerError();
                setBranch(event.target.value);
              }}
            />
          </Label>
          {touched && branchMessage && <ErrorText>{branchMessage}</ErrorText>}
        </Stack>
        <Stack $gap={1}>
          <Label>
            Comando de setup da cópia de trabalho
            <TextArea
              rows={3}
              maxLength={SETUP_MAX}
              spellCheck={false}
              placeholder={SETUP_PLACEHOLDER}
              value={setupCommand}
              aria-invalid={setupMessage ? true : undefined}
              aria-describedby={setupMessage ? `${setupErrorId} ${setupErrorId}-help` : `${setupErrorId}-help`}
              onChange={(event) => {
                clearServerError();
                setSetupCommand(event.target.value);
              }}
            />
          </Label>
          {setupMessage && <ErrorText id={setupErrorId}>{setupMessage}</ErrorText>}
          <Muted id={`${setupErrorId}-help`}>
            Executado dentro de cada cópia nova, antes dos agentes. Se falhar, o job falha e o setup roda de novo na
            próxima tentativa. Limite de 30 minutos.
          </Muted>
        </Stack>
        <Stack $gap={1}>
          <Label>
            Diretório de ADRs
            <Input
              value={adrDir}
              $mono
              maxLength={ADR_MAX}
              spellCheck={false}
              aria-invalid={adrMessage ? true : undefined}
              aria-describedby={adrMessage ? `${adrErrorId} ${adrErrorId}-help` : `${adrErrorId}-help`}
              onChange={(event) => {
                clearServerError();
                setAdrDir(event.target.value);
              }}
            />
          </Label>
          {adrMessage && <ErrorText id={adrErrorId}>{adrMessage}</ErrorText>}
          <Muted id={`${adrErrorId}-help`}>
            {project.write_adrs
              ? 'Onde as ADRs das decisões técnicas são gravadas na feature branch ao aprovar um épico. Caminho relativo ao repositório.'
              : 'Não está em uso enquanto «Gravar ADRs nos repositórios» estiver desligado; o valor é preservado se a opção for religada.'}
          </Muted>
        </Stack>
        {generalError && <ErrorText role="alert">{generalError}</ErrorText>}
        <Row $justify="flex-end">
          <Button type="button" $variant="ghost" onClick={onClose}>
            Cancelar
          </Button>
          <Button type="submit" $variant="primary" disabled={save.isPending || invalid}>
            <Save size={14} aria-hidden /> {link ? 'Salvar' : 'Adicionar'}
          </Button>
        </Row>
      </Stack>
    </Modal>
  );
}

/** "Repositórios" section of the project properties: list, add, edit and safe unlink (D1, D15, D21). */
export function ProjectRepositories({ project }: { project: Project }) {
  const queryClient = useQueryClient();
  const { data: current } = useQuery({
    queryKey: queryKeys.project(project.id),
    queryFn: () => api.getProject(project.id),
    initialData: project,
    staleTime: Infinity,
  });
  const repositories = current.repositories;
  const [editing, setEditing] = useState<{ link: ProjectRepository | null } | null>(null);
  const [unlinking, setUnlinking] = useState<ProjectRepository | null>(null);
  const [blockers, setBlockers] = useState<RepositoryUnlinkBlockers | null>(null);

  const unlink = useMutation({
    mutationFn: (link: ProjectRepository) => api.unlinkProjectRepository(project.id, link.id),
    onSuccess: (_, link) => {
      updateProjectRepositories(queryClient, project, (items) => items.filter((item) => item.id !== link.id));
      setUnlinking(null);
      setBlockers(null);
      void queryClient.invalidateQueries({ queryKey: queryKeys.projects });
      void queryClient.invalidateQueries({ queryKey: queryKeys.projectRepositories(project.id) });
      void queryClient.invalidateQueries({ queryKey: queryKeys.boards(project.id) });
      void queryClient.invalidateQueries({ queryKey: queryKeys.repositoryAccess(project.id) });
    },
    onError: (error) => {
      if (errorCode(error) !== 'repository_unlink_blocked') return;
      setBlockers(errorField<RepositoryUnlinkBlockers>(error, 'blockers') ?? { cards: [], epics: [] });
    },
  });

  const openUnlink = (link: ProjectRepository) => {
    unlink.reset();
    setBlockers(null);
    setUnlinking(link);
  };

  const closeUnlink = () => {
    if (unlink.isPending) return;
    unlink.reset();
    setBlockers(null);
    setUnlinking(null);
  };

  const saved = (link: ProjectRepository) => {
    updateProjectRepositories(queryClient, project, (items) => {
      const exists = items.some((item) => item.id === link.id);
      return exists ? items.map((item) => (item.id === link.id ? link : item)) : [...items, link];
    });
    void queryClient.invalidateQueries({ queryKey: queryKeys.projects });
    void queryClient.invalidateQueries({ queryKey: queryKeys.projectRepositories(project.id) });
    void queryClient.invalidateQueries({ queryKey: queryKeys.repositoryAccess(project.id) });
  };

  const blockerCount = (blockers?.cards.length ?? 0) + (blockers?.epics.length ?? 0);

  return (
    <DividedSection aria-label="Repositórios">
      <SectionHeader
        title="Repositórios"
        level={3}
        actions={
          <Button type="button" $variant="primary" $size="sm" onClick={() => setEditing({ link: null })}>
            <Plus size={14} aria-hidden /> Adicionar repositório
          </Button>
        }
      />
      <PlainList $gap={2}>
        {repositories.map((link) => (
          <InsetCard as="li" key={link.id} $gap={2} $padding={3}>
            <Row $justify="space-between" $align="flex-start" $gap={2}>
              <Stack $gap={1} $minWidth={0}>
                <Row $gap={1.5}>
                  <Text as="strong" $size="base" $weight={600}>
                    {link.label}
                  </Text>
                  {link.alias && <Muted $mono>{link.repo_slug}</Muted>}
                </Row>
                <Row $gap={1}>
                  <Muted $mono>{link.repo_url}</Muted>
                  <IconLink
                    href={repoWebUrl(link.repo_url)}
                    aria-label={`Abrir ${link.label} no GitHub`}
                    title={`Abrir ${link.label} no GitHub`}
                    $tone="muted"
                    $size="sm"
                    external
                  >
                    <ExternalLink size={14} aria-hidden />
                  </IconLink>
                </Row>
                <Muted>
                  Branch base: <InlineCode>{link.default_branch}</InlineCode> ·{' '}
                  {current.write_adrs ? (
                    <>
                      ADRs: <InlineCode>{link.adr_dir}</InlineCode>
                    </>
                  ) : (
                    'ADRs no comentário do PR'
                  )}
                  {link.worktree_setup_command !== null && (
                    <>
                      {' '}
                      · Setup: <InlineCode>{link.worktree_setup_command}</InlineCode>
                    </>
                  )}
                </Muted>
              </Stack>
              <Row $gap={1} $wrap={false}>
                <Button type="button" $size="sm" onClick={() => setEditing({ link })}>
                  <Pencil size={13} aria-hidden /> Editar
                </Button>
                <Button type="button" $variant="ghost" $size="sm" onClick={() => openUnlink(link)}>
                  Desvincular
                </Button>
              </Row>
            </Row>
          </InsetCard>
        ))}
      </PlainList>
      {editing && (
        <RepositoryFormModal
          project={current}
          link={editing.link}
          onClose={() => setEditing(null)}
          onSaved={saved}
        />
      )}
      {unlinking && (
        <ConfirmDialog
          title="Desvincular repositório"
          message={
            <>
              Desvincular <strong>{unlinking.label}</strong> do projeto? O vínculo fica somente leitura e o histórico é
              preservado. Para reativá-lo, inclua o mesmo repositório novamente.
            </>
          }
          confirmLabel={blockers ? 'Tentar novamente' : 'Desvincular'}
          danger
          pending={unlink.isPending}
          error={unlink.error ? repositoryErrorMessage(unlink.error) : null}
          onConfirm={() => unlink.mutate(unlinking)}
          onCancel={closeUnlink}
        >
          {blockers && (
            <Stack $gap={2}>
              {blockerCount === 0 ? (
                <Muted>Ainda há trabalho ativo no projeto.</Muted>
              ) : (
                <>
                  {blockers.cards.length > 0 && (
                    <Stack $gap={1}>
                      <Text $size="sm" $weight={600}>
                        Cards não arquivados
                      </Text>
                      <PlainList $bordered>
                        {blockers.cards.map((card) => (
                          <li key={card.card_id}>
                            <Muted $mono>{card.key}</Muted>
                          </li>
                        ))}
                      </PlainList>
                    </Stack>
                  )}
                  {blockers.epics.length > 0 && (
                    <Stack $gap={1}>
                      <Text $size="sm" $weight={600}>
                        Épicos não concluídos nem arquivados
                      </Text>
                      <PlainList $bordered>
                        {blockers.epics.map((epic) => (
                          <li key={epic.epic_id}>
                            <Muted>{epic.title}</Muted>
                          </li>
                        ))}
                      </PlainList>
                    </Stack>
                  )}
                </>
              )}
            </Stack>
          )}
        </ConfirmDialog>
      )}
    </DividedSection>
  );
}

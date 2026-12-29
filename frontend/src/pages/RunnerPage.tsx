import { useMutation, useQueryClient } from '@tanstack/react-query';
import { RefreshCw, Trash2 } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { DeleteCloneModal } from '../components/projects/DeleteCloneModal';
import { RESCAN_LABEL } from '../components/projects/ProjectMachines';
import { RunnerSetup } from '../components/projects/RunnerSetup';
import { useDocumentTitle } from '../hooks/useDocumentTitle';
import { useMyRunners } from '../hooks/useMyRunners';
import { queryKeys, useRunnerSocket } from '../hooks/useWebSocket';
import { RUNNER_LABEL } from '../routes/paths';
import { errorMessage, api } from '../services/api';
import {
  Badge,
  Button,
  DescriptionList,
  ErrorText,
  InlineCode,
  Label,
  LoadingState,
  Muted,
  Notice,
  PageHeader,
  Panel,
  PlainList,
  Row,
  SectionHeader,
  Select,
  Stack,
  Text,
} from '../components/ui';
import type { DeleteCloneTarget } from '../components/projects/DeleteCloneModal';
import type { RunnerClone, RunnerMachine, RunnerProject } from '../types/api';
import { removalReasonText } from '../utils/clone';
import { formatBytes } from '../utils/formatBytes';

/** The choices of a machine's `max_parallel` (D6). */
export const MAX_PARALLEL_OPTIONS = [1, 2, 3, 4, 5, 6, 7, 8];

const HARNESS_TITLES: Record<string, string> = { codex: 'o Codex', agy: 'o Antigravity', claude: 'o Claude' };

function harnessTitle(harness: string): string {
  return HARNESS_TITLES[harness] ?? harness;
}

function lastContact(value: string | null): string {
  return value ? new Date(value).toLocaleString('pt-BR') : 'nunca';
}

/** Size of the clone and worktrees as last measured (D5). */
export function projectSizeText(project: Pick<RunnerProject, 'size_bytes' | 'worktrees_size_bytes'>): string {
  if (project.size_bytes === null) return 'tamanho desconhecido';
  const worktrees = project.worktrees_size_bytes;
  if (!worktrees) return `${formatBytes(project.size_bytes)} em disco`;
  return `${formatBytes(project.size_bytes)} em disco (${formatBytes(worktrees)} em worktrees)`;
}

/** Git state of the clone at the last measurement (RF-29, D7). */
export function gitStateText(project: Pick<RunnerProject, 'dirty' | 'branch' | 'off_default_branch'>): string {
  if (project.dirty === null && project.branch === null) return 'estado git desconhecido';
  const parts = [project.branch ? `branch ${project.branch}` : 'HEAD desanexado'];
  if (project.dirty) parts.push('mudanças locais');
  if (project.off_default_branch) parts.push('fora do branch padrão');
  return parts.join(' · ');
}

/** One "Verificar agora" per online machine when the page opens (D5), never again for the same machine. */
function useRescanOnOpen(runners: RunnerMachine[] | undefined): void {
  const requested = useRef(new Set<string>());
  useEffect(() => {
    for (const runner of runners ?? []) {
      if (!runner.online || requested.current.has(runner.id)) continue;
      requested.current.add(runner.id);
      void api.rescanRunner(runner.id).catch(() => undefined);
    }
  }, [runners]);
}

function RunnerCard({ runner }: { runner: RunnerMachine }) {
  const queryClient = useQueryClient();
  const [deleting, setDeleting] = useState<DeleteCloneTarget | null>(null);
  const update = useMutation({
    mutationFn: (maxParallel: number) => api.updateRunner(runner.id, { max_parallel: maxParallel }),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: queryKeys.myRunners }),
  });
  const rescan = useMutation({
    mutationFn: () => api.rescanRunner(runner.id),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: queryKeys.myRunners }),
  });
  const limitId = `runner-limit-${runner.id}`;
  const harnesses = runner.harnesses ?? [];
  const clones: RunnerClone[] | undefined =
    runner.clones !== undefined && (runner.clones.length > 0 || runner.projects.length === 0)
      ? runner.clones
      : undefined;
  const removedClones = runner.removed_clones;
  const unsupported = runner.unsupported_harnesses ?? [];
  const outdated =
    runner.online &&
    (clones
      ? clones.some((clone) => !clone.can_delete)
      : runner.projects.some((project) => !project.can_delete));
  return (
    <Panel $gap={3} aria-label={runner.name}>
      <SectionHeader
        title={runner.name}
        actions={
          <Row $wrap={false}>
            <Badge $tone={runner.online ? 'success' : 'neutral'} $size="sm">
              {runner.online ? 'Online' : 'Offline'}
            </Badge>
            {runner.online && (
              <Button type="button" disabled={rescan.isPending} onClick={() => rescan.mutate()}>
                <RefreshCw size={14} aria-hidden /> {RESCAN_LABEL}
              </Button>
            )}
          </Row>
        }
      />
      <DescriptionList>
        <dt>Versão</dt>
        <dd>{runner.version ?? 'desconhecida'}</dd>
        <dt>Último contato</dt>
        <dd>{lastContact(runner.last_seen_at)}</dd>
        <dt>Jobs ativos</dt>
        <dd>
          {runner.active_jobs} de {runner.max_parallel}
        </dd>
        <dt>Espaço em disco</dt>
        <dd>{formatBytes(runner.total_size_bytes)}</dd>
        <dt>Harnesses CLI</dt>
        <dd>
          {harnesses.length > 0 ? (
            <PlainList $inline $gap={2} aria-label={`Harnesses CLI de ${runner.name}`}>
              {harnesses.map((harness) => (
                <li key={harness}>
                  <Badge $mono $size="sm">
                    {harness}
                  </Badge>
                </li>
              ))}
            </PlainList>
          ) : (
            <Muted>Nenhum CLI detectado no PATH desta máquina.</Muted>
          )}
        </dd>
        <dt>{clones ? 'Clones e projetos atendidos' : 'Projetos atendidos'}</dt>
        <dd>
          {clones ? (
            clones.length ? (
              <PlainList $divided aria-label={`Clones e projetos atendidos por ${runner.name}`}>
                {clones.map((clone) => {
                  const primaryLink = clone.projects[0];
                  return (
                    <Stack as="li" $gap={1} key={`${clone.repo_name ?? ''}:${clone.path ?? ''}`}>
                      <Text as="strong" $weight={600} $size="base">
                        {clone.repo_name ?? clone.path ?? 'repositório'}
                      </Text>
                      <InlineCode>{clone.path ?? 'pasta raiz desconhecida'}</InlineCode>
                      <Muted>{projectSizeText(clone)}</Muted>
                      <Muted>Última atividade: {lastContact(clone.last_activity_at)}</Muted>
                      <Muted>Git: {gitStateText(clone)}</Muted>
                      {clone.projects.length > 0 && (
                        <PlainList $bullets aria-label={`Vínculos em ${clone.repo_name ?? runner.name}`}>
                          {clone.projects.map((link) => (
                            <li key={`${link.id}:${link.repository_id}`}>
                              {link.name} · {link.label}
                              {link.unlinked ? ' (desvinculado)' : ''}
                            </li>
                          ))}
                        </PlainList>
                      )}
                      {clone.can_delete && primaryLink && (
                        <Row>
                          <Button
                            type="button"
                            $variant="danger"
                            onClick={() =>
                              setDeleting({
                                projectId: primaryLink.id,
                                repositoryId: primaryLink.repository_id,
                                runnerId: runner.id,
                                runnerName: runner.name,
                                repoName: clone.repo_name,
                                path: clone.path,
                              })
                            }
                          >
                            <Trash2 size={14} aria-hidden /> Excluir clone
                          </Button>
                        </Row>
                      )}
                    </Stack>
                  );
                })}
              </PlainList>
            ) : (
              <Muted>Nenhum clone de repositório encontrado na pasta raiz.</Muted>
            )
          ) : runner.projects.length ? (
            <PlainList $divided aria-label={`Projetos atendidos por ${runner.name}`}>
              {runner.projects.map((project) => (
                <Stack as="li" $gap={1} key={project.id}>
                  <Text as="strong" $weight={600} $size="base">
                    {project.name}
                  </Text>
                  <InlineCode>{project.path ?? 'pasta raiz desconhecida'}</InlineCode>
                  <Muted>{projectSizeText(project)}</Muted>
                  <Muted>Última atividade: {lastContact(project.last_activity_at)}</Muted>
                  <Muted>Git: {gitStateText(project)}</Muted>
                  {project.can_delete && (
                    <Row>
                      <Button
                        type="button"
                        $variant="danger"
                        onClick={() =>
                          setDeleting({
                            projectId: project.id,
                            runnerId: runner.id,
                            runnerName: runner.name,
                            repoName: project.repo_name,
                            path: project.path,
                          })
                        }
                      >
                        <Trash2 size={14} aria-hidden /> Excluir clone
                      </Button>
                    </Row>
                  )}
                </Stack>
              ))}
            </PlainList>
          ) : (
            <Muted>Nenhum clone de projeto encontrado na pasta raiz.</Muted>
          )}
        </dd>
      </DescriptionList>
      {outdated && <Muted>Atualize o runner desta máquina para excluir clones.</Muted>}
      {unsupported.length > 0 && (
        <Notice $tone="warning" role="status" aria-label={`Runner desatualizado de ${runner.name}`}>
          <strong>Runner desatualizado</strong>
          <Muted>
            Esta máquina ainda não suporta {unsupported.map(harnessTitle).join(', ')}. Atualize o Runner e reconecte
            para usar agentes com essa ferramenta.
          </Muted>
        </Notice>
      )}
      {removedClones && removedClones.length > 0 ? (
        <Notice $tone="warning" role="status" aria-label={`Clones removidos de ${runner.name}`}>
          <strong>Pastas removidas ou invalidadas fora da plataforma</strong>
          <PlainList $bullets>
            {removedClones.map((clone) => (
              <li key={`${clone.repo_name ?? ''}:${clone.path ?? ''}`}>
                <strong>{clone.repo_name ?? clone.path ?? 'repositório'}</strong>
                {clone.path ? ` (${clone.path})` : ''}: {removalReasonText(clone.removal_reason)} em{' '}
                {new Date(clone.removed_externally_at).toLocaleString('pt-BR')}
                {clone.projects.length > 0
                  ? ` · projetos: ${clone.projects.map((p) => `${p.name} (${p.label})`).join(', ')}`
                  : ''}
                .
              </li>
            ))}
          </PlainList>
          <Muted>A próxima ação que precise do código pedirá confirmação de clone.</Muted>
        </Notice>
      ) : (
        runner.removed_projects.length > 0 && (
          <Notice $tone="warning" role="status" aria-label={`Projetos removidos de ${runner.name}`}>
            <strong>Pastas removidas ou invalidadas fora da plataforma</strong>
            <PlainList $bullets>
              {runner.removed_projects.map((project) => (
                <li key={project.id}>
                  <strong>{project.name}</strong>
                  {project.path ? ` (${project.path})` : ''}: {removalReasonText(project.removal_reason)} em{' '}
                  {new Date(project.removed_externally_at).toLocaleString('pt-BR')}.
                </li>
              ))}
            </PlainList>
            <Muted>A próxima ação que precise do código pedirá confirmação de clone.</Muted>
          </Notice>
        )
      )}
      <Label htmlFor={limitId}>
        Limite de jobs em paralelo nesta máquina
        <Select
          id={limitId}
          value={update.isPending && update.variables !== undefined ? update.variables : runner.max_parallel}
          disabled={update.isPending}
          onChange={(event) => update.mutate(Number(event.target.value))}
        >
          {MAX_PARALLEL_OPTIONS.map((n) => (
            <option key={n} value={n}>
              {n}
            </option>
          ))}
        </Select>
      </Label>
      {update.error && <ErrorText role="alert">{errorMessage(update.error)}</ErrorText>}
      {rescan.isSuccess && <Muted role="status">A máquina está verificando a pasta raiz.</Muted>}
      {rescan.error && <ErrorText role="alert">{errorMessage(rescan.error)}</ErrorText>}
      {deleting && (
        <DeleteCloneModal
          target={deleting}
          onClose={() => setDeleting(null)}
        />
      )}
    </Panel>
  );
}

/**
 * The user's own runner machines (D12): live status, version, the projects each serves and its job limit.
 * Each machine shows its total disk usage, the clone of every project with path, size, last activity and git
 * state, and deletes a clone through the shared modal (epic 2866c246, D5, D7, D8). Opening the page rescans
 * every online machine on demand; RUNNER_STATUS and CLONE_STATE refresh it in real time.
 */
export function RunnerPage() {
  useDocumentTitle(RUNNER_LABEL);
  useRunnerSocket();
  const { runners, anyOnline, isPending, error } = useMyRunners();
  useRescanOnOpen(runners);

  return (
    <>
      <PageHeader
        title={RUNNER_LABEL}
        description="As máquinas que executam os seus agentes. Só você vê os seus runners."
      />
      {isPending && <LoadingState />}
      {error && <ErrorText role="alert">{errorMessage(error)}</ErrorText>}
      {runners && (
        <>
          <div>
            <Badge
              $tone={anyOnline ? 'success' : 'neutral'}
              $dot
              role="status"
              aria-label={anyOnline ? 'Runner online' : 'Runner offline'}
            >
              {anyOnline ? 'Runner online' : 'Runner offline'}
            </Badge>
          </div>
          {runners.map((runner) => (
            <RunnerCard key={runner.id} runner={runner} />
          ))}
          {!anyOnline && <RunnerSetup />}
        </>
      )}
    </>
  );
}

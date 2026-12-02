import { useMutation, useQueryClient } from '@tanstack/react-query';
import styled from 'styled-components';
import { RunnerSetup } from '../components/projects/RunnerSetup';
import { useDocumentTitle } from '../hooks/useDocumentTitle';
import { useMyRunners } from '../hooks/useMyRunners';
import { queryKeys, useRunnerSocket } from '../hooks/useWebSocket';
import { RUNNER_LABEL } from '../routes/paths';
import { errorMessage, api } from '../services/api';
import { ErrorText, Label, Muted, Panel } from '../styles/ui';
import type { RunnerMachine } from '../types/api';

/** The choices of a machine's `max_parallel` (D6). */
export const MAX_PARALLEL_OPTIONS = [1, 2, 3, 4, 5, 6, 7, 8];

const Header = styled.header`
  display: flex;
  flex-direction: column;
  gap: 4px;
  h1 { margin: 0; font-size: 20px; }
`;

const Status = styled.span<{ $on: boolean }>`
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 3px 10px;
  border-radius: 999px;
  font-size: 12px;
  background: ${({ theme }) => theme.colors.surfaceRaised};
  color: ${({ $on, theme }) => ($on ? theme.colors.success : theme.colors.textMuted)};
  &::before {
    content: '';
    width: 8px;
    height: 8px;
    border-radius: 50%;
    background: ${({ $on, theme }) => ($on ? theme.colors.success : theme.colors.warning)};
  }
`;

const Machine = styled(Panel)`
  display: flex;
  flex-direction: column;
  gap: ${({ theme }) => theme.space(3)};
  header { display: flex; align-items: center; gap: ${({ theme }) => theme.space(2)}; }
  h2 { margin: 0; font-size: 16px; }
  dl { display: grid; grid-template-columns: max-content 1fr; gap: 6px 16px; margin: 0; font-size: 13px; }
  dt { color: ${({ theme }) => theme.colors.textMuted}; }
  dd { margin: 0; }
  ul { margin: 0; padding-left: 18px; }
`;

const Select = styled.select`
  padding: 8px 10px;
  border-radius: ${({ theme }) => theme.radii.sm};
  border: 1px solid ${({ theme }) => theme.colors.border};
  background: ${({ theme }) => theme.colors.bg};
  color: ${({ theme }) => theme.colors.text};
`;

const HarnessList = styled.ul`
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  list-style: none;
  margin: 0;
  && {
    padding-left: 0;
  }
`;

const HarnessBadge = styled.li`
  display: inline-flex;
  align-items: center;
  padding: 1px 8px;
  border-radius: 999px;
  font-family: ${({ theme }) => theme.font.mono};
  font-size: 11px;
  color: ${({ theme }) => theme.colors.text};
  background: ${({ theme }) => theme.colors.surfaceRaised};
  border: 1px solid ${({ theme }) => theme.colors.border};
`;

function lastContact(value: string | null): string {
  return value ? new Date(value).toLocaleString('pt-BR') : 'nunca';
}

function RunnerCard({ runner }: { runner: RunnerMachine }) {
  const queryClient = useQueryClient();
  const update = useMutation({
    mutationFn: (maxParallel: number) => api.updateRunner(runner.id, { max_parallel: maxParallel }),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: queryKeys.myRunners }),
  });
  const limitId = `runner-limit-${runner.id}`;
  const harnesses = runner.harnesses ?? [];
  return (
    <Machine aria-label={runner.name}>
      <header>
        <h2>{runner.name}</h2>
        <Status $on={runner.online}>{runner.online ? 'Online' : 'Offline'}</Status>
      </header>
      <dl>
        <dt>Versão</dt>
        <dd>{runner.version ?? 'desconhecida'}</dd>
        <dt>Último contato</dt>
        <dd>{lastContact(runner.last_seen_at)}</dd>
        <dt>Jobs ativos</dt>
        <dd>
          {runner.active_jobs} de {runner.max_parallel}
        </dd>
        <dt>Harnesses CLI</dt>
        <dd>
          {harnesses.length > 0 ? (
            <HarnessList aria-label={`Harnesses CLI de ${runner.name}`}>
              {harnesses.map((harness) => (
                <HarnessBadge key={harness}>{harness}</HarnessBadge>
              ))}
            </HarnessList>
          ) : (
            <Muted>Nenhum CLI detectado no PATH desta máquina.</Muted>
          )}
        </dd>
        <dt>Projetos atendidos</dt>
        <dd>
          {runner.projects.length ? (
            <ul aria-label={`Projetos atendidos por ${runner.name}`}>
              {runner.projects.map((p) => (
                <li key={p.id}>{p.name}</li>
              ))}
            </ul>
          ) : (
            <Muted>Nenhum clone de projeto encontrado na pasta raiz.</Muted>
          )}
        </dd>
      </dl>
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
    </Machine>
  );
}

/**
 * The user's own runner machines (D12): live status, version, the projects each serves and its job limit.
 * While none is online, the steps to install and start one. RUNNER_STATUS refreshes it in real time.
 */
export function RunnerPage() {
  useDocumentTitle(RUNNER_LABEL);
  useRunnerSocket();
  const { runners, anyOnline, isPending, error } = useMyRunners();

  return (
    <>
      <Header>
        <h1>{RUNNER_LABEL}</h1>
        <Muted>As máquinas que executam os seus agentes. Só você vê os seus runners.</Muted>
      </Header>
      {isPending && <Muted>Carregando…</Muted>}
      {error && <ErrorText role="alert">{errorMessage(error)}</ErrorText>}
      {runners && (
        <>
          <div>
            <Status $on={anyOnline} role="status" aria-label={anyOnline ? 'Runner online' : 'Runner offline'}>
              {anyOnline ? 'Runner online' : 'Runner offline'}
            </Status>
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

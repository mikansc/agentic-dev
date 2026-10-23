import { useMutation, useQueryClient } from '@tanstack/react-query';
import { Copy, KeyRound } from 'lucide-react';
import { useState } from 'react';
import styled from 'styled-components';
import { queryKeys } from '../../hooks/useWebSocket';
import { api, API_BASE_URL, errorMessage } from '../../services/api';
import { Button, ErrorText, Muted, Panel, Row } from '../../styles/ui';
import type { Project } from '../../types/api';

const Code = styled.pre`
  margin: 0;
  padding: ${({ theme }) => theme.space(3)};
  background: ${({ theme }) => theme.colors.terminalBg};
  border-radius: ${({ theme }) => theme.radii.sm};
  font-family: ${({ theme }) => theme.font.mono};
  font-size: 12px;
  overflow-x: auto;
`;

export function runnerCommand(token: string): string {
  return `agentic-runner start --token ${token} --server-url ${API_BASE_URL.replace(/^http/, 'ws')} --repo /caminho/do/clone`;
}

/** Token is shown only right after it is issued; afterwards only its prefix is known. */
export function RunnerSetup({ project, freshToken }: { project: Project; freshToken?: string | null }) {
  const queryClient = useQueryClient();
  const [token, setToken] = useState<string | null>(freshToken ?? null);
  const rotate = useMutation({
    mutationFn: () => api.rotateToken(project.id),
    onSuccess: (res) => {
      setToken(res.runner_token);
      void queryClient.invalidateQueries({ queryKey: queryKeys.project(project.id) });
    },
  });

  return (
    <Panel style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
      <Row $justify="space-between">
        <strong>Local Runner</strong>
        <Muted>
          {project.runner_online ? `Online: ${project.runners.join(', ')}` : 'Nenhum runner conectado'}
        </Muted>
      </Row>
      <Muted>
        O runner conecta de saída (WSS) ao backend — nenhuma porta é aberta na sua máquina. Execute no clone local do
        repositório {project.repo_url}:
      </Muted>
      {token ? (
        <>
          <Code data-testid="runner-command">{runnerCommand(token)}</Code>
          <Row>
            <Button onClick={() => void navigator.clipboard?.writeText(runnerCommand(token))}>
              <Copy size={14} /> Copiar comando
            </Button>
            <Muted>Guarde o token: ele não será exibido novamente.</Muted>
          </Row>
        </>
      ) : (
        <Code>{runnerCommand(`${project.runner_token_prefix ?? 'proj_tok_'}…`)}</Code>
      )}
      <div>
        <Button $variant="danger" onClick={() => rotate.mutate()} disabled={rotate.isPending}>
          <KeyRound size={14} /> Gerar novo token (revoga o atual)
        </Button>
      </div>
      {rotate.error && <ErrorText>{errorMessage(rotate.error)}</ErrorText>}
    </Panel>
  );
}

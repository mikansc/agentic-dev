import type { ReactNode } from 'react';
import { Link } from 'react-router';
import styled from 'styled-components';
import { TOKENS_PATH } from '../../routes/paths';
import { API_BASE_URL } from '../../services/api';
import { CopyableCode, Muted, Panel, SectionHeader } from '../ui';

export interface RunnerStep {
  title: string;
  command: string;
  hint: ReactNode;
}

/** Installs the runner from the Agentic Dev repository, putting `agentic-runner` on the PATH. */
export const INSTALL_COMMAND = 'uv tool install ./runner';
export const SETUP_COMMAND = 'agentic-runner setup';
export const START_COMMAND = 'agentic-runner start';

const Steps = styled.ol`
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: ${({ theme }) => theme.space(3)};
`;

const Step = styled.li`
  display: flex;
  flex-direction: column;
  gap: 6px;
  a { color: ${({ theme }) => theme.colors.primary}; }
`;

/** The three commands that bring a machine online: install, configure (server and token), start. */
export function runnerSteps(serverUrl: string = API_BASE_URL): RunnerStep[] {
  return [
    {
      title: 'Instalar',
      command: INSTALL_COMMAND,
      hint: (
        <>
          Na raiz do repositório do Agentic Dev, com o <code>uv</code> instalado. Precisa também do <code>gh</code>{' '}
          autenticado e do Claude Code no PATH.
        </>
      ),
    },
    {
      title: 'Configurar',
      command: SETUP_COMMAND,
      hint: (
        <>
          Informe a URL do servidor (<code>{serverUrl}</code>), um token de runner e a pasta com os clones dos projetos.{' '}
          <Link to={TOKENS_PATH}>Criar um token de runner</Link>
        </>
      ),
    },
    {
      title: 'Iniciar',
      command: START_COMMAND,
      hint: 'O runner roda em segundo plano e aparece online aqui em alguns segundos.',
    },
  ];
}

/** How to install and start a runner on this machine, shown while none of the user's machines is online. */
export function RunnerSetup() {
  return (
    <Panel $gap={3} aria-label="Instalar o runner">
      <SectionHeader title="Conectar um runner" />
      <Muted>
        O runner executa os agentes na sua máquina. Ele se autentica com um token de runner seu, um por máquina,
        criado em Tokens de acesso com o escopo Runner.
      </Muted>
      <Steps>
        {runnerSteps().map((step, index) => (
          <Step key={step.command}>
            <strong>
              {index + 1}. {step.title}
            </strong>
            <CopyableCode value={step.command} ariaLabel={`Copiar ${step.command}`} />
            <Muted>{step.hint}</Muted>
          </Step>
        ))}
      </Steps>
    </Panel>
  );
}

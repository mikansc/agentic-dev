import { Check, Copy } from 'lucide-react';
import { useEffect, useRef, useState, type ReactNode } from 'react';
import { Link } from 'react-router';
import styled from 'styled-components';
import { TOKENS_PATH } from '../../routes/paths';
import { API_BASE_URL } from '../../services/api';
import { Button, ErrorText, Muted, Panel } from '../../styles/ui';

/** How long the "Copiado!" feedback stays on a step. */
export const COPIED_FEEDBACK_MS = 2000;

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

const CommandRow = styled.div`
  display: flex;
  align-items: center;
  gap: ${({ theme }) => theme.space(2)};
  code {
    flex: 1;
    padding: 8px 10px;
    border-radius: ${({ theme }) => theme.radii.sm};
    background: ${({ theme }) => theme.colors.bg};
    border: 1px solid ${({ theme }) => theme.colors.border};
    font-family: ${({ theme }) => theme.font.mono};
    font-size: 13px;
  }
`;

function CopyCommand({ command }: { command: string }) {
  const [state, setState] = useState<'idle' | 'copied' | 'error'>('idle');
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  useEffect(() => () => {
    if (timer.current) clearTimeout(timer.current);
  }, []);

  async function copy() {
    if (timer.current) clearTimeout(timer.current);
    let next: 'copied' | 'error' = 'error';
    try {
      if (navigator.clipboard?.writeText) {
        await navigator.clipboard.writeText(command);
        next = 'copied';
      }
    } catch {
      next = 'error';
    }
    setState(next);
    timer.current = setTimeout(() => setState('idle'), COPIED_FEEDBACK_MS);
  }

  return (
    <>
      <CommandRow>
        <code>{command}</code>
        <Button type="button" aria-label={`Copiar ${command}`} onClick={() => void copy()}>
          {state === 'copied' ? <Check size={14} aria-hidden /> : <Copy size={14} aria-hidden />}
          {state === 'copied' ? 'Copiado!' : 'Copiar'}
        </Button>
      </CommandRow>
      {state === 'error' && <ErrorText role="status">Não foi possível copiar. Copie o comando manualmente.</ErrorText>}
    </>
  );
}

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
    <Panel style={{ display: 'flex', flexDirection: 'column', gap: 12 }} aria-label="Instalar o runner">
      <strong>Conectar um runner</strong>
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
            <CopyCommand command={step.command} />
            <Muted>{step.hint}</Muted>
          </Step>
        ))}
      </Steps>
    </Panel>
  );
}

import { Link } from 'react-router';
import styled from 'styled-components';
import { TOKENS_PATH } from '../../routes/paths';
import { Muted, Panel } from '../../styles/ui';
import type { Project } from '../../types/api';

const LinkRow = styled.div`
  a { color: ${({ theme }) => theme.colors.primary}; }
`;

/**
 * The project no longer owns a runner token (AD-134): a runner authenticates with a user's
 * runner-scoped token. Connection and per-machine status arrive with AD-135.
 */
export function RunnerSetup({ project }: { project: Project }) {
  return (
    <Panel style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
      <strong>Local Runner</strong>
      <Muted>
        O runner de <strong>{project.name}</strong> se autentica com um token de runner do usuário, criado em Tokens de
        acesso com o escopo Runner. O token aparece uma única vez, na criação.
      </Muted>
      <Muted>A conexão e o status dos runners deste projeto serão exibidos aqui na próxima entrega (AD-135).</Muted>
      <LinkRow>
        <Link to={TOKENS_PATH}>Criar ou revogar um token de runner</Link>
      </LinkRow>
    </Panel>
  );
}

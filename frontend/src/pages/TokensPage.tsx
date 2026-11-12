import { useQueryClient } from '@tanstack/react-query';
import { KeyRound } from 'lucide-react';
import { useState } from 'react';
import styled from 'styled-components';
import { CreateTokenDialog } from '../components/tokens/CreateTokenDialog';
import { RevokeTokenDialog } from '../components/tokens/RevokeTokenDialog';
import { TokenList } from '../components/tokens/TokenList';
import { TokenRevealDialog } from '../components/tokens/TokenRevealDialog';
import { useDocumentTitle } from '../hooks/useDocumentTitle';
import { useTokens } from '../hooks/useTokens';
import { queryKeys } from '../hooks/useWebSocket';
import { TOKENS_LABEL } from '../routes/paths';
import { errorMessage } from '../services/api';
import { Button, ErrorText, Muted } from '../styles/ui';
import type { PersonalToken, PersonalTokenIssued, TokenScope } from '../types/api';

const Header = styled.header`
  display: flex;
  align-items: flex-start;
  gap: ${({ theme }) => theme.space(3)};
  div { display: flex; flex-direction: column; gap: 4px; flex: 1; }
  h1 { margin: 0; font-size: 20px; }
`;

const ScopeFilter = styled.select`
  align-self: flex-start;
  padding: 6px 10px;
  border-radius: ${({ theme }) => theme.radii.sm};
  border: 1px solid ${({ theme }) => theme.colors.border};
  background: ${({ theme }) => theme.colors.bg};
  color: ${({ theme }) => theme.colors.text};
`;

type Filter = 'all' | TokenScope;

export function TokensPage() {
  useDocumentTitle(TOKENS_LABEL);
  const queryClient = useQueryClient();
  const tokens = useTokens();
  const [creating, setCreating] = useState(false);
  const [issued, setIssued] = useState<PersonalTokenIssued | null>(null);
  const [revoking, setRevoking] = useState<PersonalToken | null>(null);
  const [filter, setFilter] = useState<Filter>('all');

  const closeReveal = () => {
    // Drops the only copy of the value held by the UI.
    setIssued(null);
    void queryClient.invalidateQueries({ queryKey: queryKeys.tokens });
  };

  return (
    <>
      <Header>
        <div>
          <h1>{TOKENS_LABEL}</h1>
          <Muted>
            Use um token para conectar assistentes de IA ao Agentic Dev pelo servidor MCP ou para conectar um
            runner local. Tokens de runner só funcionam na conexão do runner. Veja o README para instalar.
          </Muted>
        </div>
        <Button type="button" $variant="primary" onClick={() => setCreating(true)}>
          <KeyRound size={14} /> Gerar token
        </Button>
      </Header>
      {tokens.isPending && <Muted>Carregando…</Muted>}
      {tokens.error && <ErrorText role="alert">{errorMessage(tokens.error)}</ErrorText>}
      {tokens.data && tokens.data.length > 0 && (
        <ScopeFilter
          aria-label="Filtrar por escopo"
          value={filter}
          onChange={(event) => setFilter(event.target.value as Filter)}
        >
          <option value="all">Todos os escopos</option>
          <option value="read">Somente leitura</option>
          <option value="write">Leitura e escrita</option>
          <option value="runner">Runner</option>
        </ScopeFilter>
      )}
      {tokens.data && (
        <TokenList
          tokens={filter === 'all' ? tokens.data : tokens.data.filter((token) => token.scope === filter)}
          onRevoke={setRevoking}
        />
      )}
      {creating && (
        <CreateTokenDialog
          onClose={() => setCreating(false)}
          onCreated={(token) => {
            setCreating(false);
            setIssued(token);
          }}
        />
      )}
      {issued && <TokenRevealDialog token={issued} onClose={closeReveal} />}
      {revoking && <RevokeTokenDialog token={revoking} onClose={() => setRevoking(null)} />}
    </>
  );
}

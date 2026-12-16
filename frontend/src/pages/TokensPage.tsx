import { useQueryClient } from '@tanstack/react-query';
import { KeyRound } from 'lucide-react';
import { useState } from 'react';
import { CreateTokenDialog } from '../components/tokens/CreateTokenDialog';
import { GitHubPatSection } from '../components/tokens/GitHubPatSection';
import { RevokeTokenDialog } from '../components/tokens/RevokeTokenDialog';
import { TokenList } from '../components/tokens/TokenList';
import { TokenRevealDialog } from '../components/tokens/TokenRevealDialog';
import { Button, ErrorText, LoadingState, PageHeader } from '../components/ui';
import { useDocumentTitle } from '../hooks/useDocumentTitle';
import { useTokens } from '../hooks/useTokens';
import { queryKeys } from '../hooks/useWebSocket';
import { TOKENS_LABEL } from '../routes/paths';
import { errorMessage } from '../services/api';
import type { PersonalToken, PersonalTokenIssued } from '../types/api';

export function TokensPage() {
  useDocumentTitle(TOKENS_LABEL);
  const queryClient = useQueryClient();
  const tokens = useTokens();
  const [creating, setCreating] = useState(false);
  const [issued, setIssued] = useState<PersonalTokenIssued | null>(null);
  const [revoking, setRevoking] = useState<PersonalToken | null>(null);

  const closeReveal = () => {
    // Drops the only copy of the value held by the UI.
    setIssued(null);
    void queryClient.invalidateQueries({ queryKey: queryKeys.tokens });
  };

  return (
    <>
      <PageHeader
        title={TOKENS_LABEL}
        description="Use um token para conectar assistentes de IA ao Agentic Dev pelo servidor MCP ou para conectar um runner local. Tokens de runner só funcionam na conexão do runner. Veja o README para instalar."
        actions={
          <Button type="button" $variant="primary" onClick={() => setCreating(true)}>
            <KeyRound size={14} /> Gerar token
          </Button>
        }
      />
      {tokens.isPending && <LoadingState />}
      {tokens.error && <ErrorText role="alert">{errorMessage(tokens.error)}</ErrorText>}
      {tokens.data && (
        <TokenList tokens={tokens.data} onRevoke={setRevoking} />
      )}
      <GitHubPatSection id="github-pat" />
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

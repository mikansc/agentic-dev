import { Ban } from 'lucide-react';
import { Badge, Button, InlineCode, Muted, Table, TableContainer, Td, Th } from '../../components/ui';
import type { PersonalToken, TokenScope, TokenState } from '../../types/api';

export const SCOPE_LABELS: Record<TokenScope, string> = {
  read: 'Somente leitura',
  write: 'Leitura e escrita',
  runner: 'Runner',
};

const STATE_LABELS: Record<TokenState, string> = {
  active: 'Ativo',
  expired: 'Expirado',
  revoked: 'Revogado',
};

function stateTone(state: TokenState): 'success' | 'warning' | 'neutral' {
  if (state === 'active') return 'success';
  if (state === 'expired') return 'warning';
  return 'neutral';
}

export function formatDate(iso: string): string {
  return new Date(iso).toLocaleString('pt-BR', { dateStyle: 'short', timeStyle: 'short' });
}

export function TokenList({ tokens, onRevoke }: { tokens: PersonalToken[]; onRevoke: (token: PersonalToken) => void }) {
  if (tokens.length === 0) return <Muted>Nenhum token gerado.</Muted>;
  return (
    <TableContainer>
      <Table>
        <thead>
          <tr>
            <Th>Nome</Th>
            <Th>Escopo</Th>
            <Th>Prefixo</Th>
            <Th>Criado em</Th>
            <Th>Expira em</Th>
            <Th>Último uso</Th>
            <Th>Estado</Th>
            <Th aria-label="Ações" />
          </tr>
        </thead>
        <tbody>
          {tokens.map((token) => (
            <tr key={token.id}>
              <Td>{token.name}</Td>
              <Td>{SCOPE_LABELS[token.scope]}</Td>
              <Td>
                <InlineCode>{token.token_prefix}…</InlineCode>
              </Td>
              <Td>{formatDate(token.created_at)}</Td>
              <Td>{token.expires_at ? formatDate(token.expires_at) : 'Nunca'}</Td>
              <Td>{token.last_used_at ? formatDate(token.last_used_at) : 'Nunca usado'}</Td>
              <Td>
                <Badge $tone={stateTone(token.state)}>{STATE_LABELS[token.state]}</Badge>
              </Td>
              <Td>
                {token.state !== 'revoked' && (
                  <Button type="button" $variant="danger" onClick={() => onRevoke(token)} aria-label={`Revogar ${token.name}`}>
                    <Ban size={14} /> Revogar
                  </Button>
                )}
              </Td>
            </tr>
          ))}
        </tbody>
      </Table>
    </TableContainer>
  );
}

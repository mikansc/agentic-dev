import { Ban } from 'lucide-react';
import styled, { type DefaultTheme } from 'styled-components';
import { Button, Muted } from '../../styles/ui';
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

function stateColor(state: TokenState, theme: DefaultTheme): string {
  if (state === 'active') return theme.colors.success;
  if (state === 'expired') return theme.colors.warning;
  return theme.colors.textMuted;
}

const Table = styled.table`
  width: 100%;
  border-collapse: collapse;
  font-size: 13px;
  th, td {
    text-align: left;
    padding: 8px 10px;
    border-bottom: 1px solid ${({ theme }) => theme.colors.border};
    vertical-align: middle;
  }
  th { color: ${({ theme }) => theme.colors.textMuted}; font-weight: 500; font-size: 12px; }
  code { font-family: ${({ theme }) => theme.font.mono}; font-size: 12px; }
`;

const Badge = styled.span<{ $state: TokenState }>`
  display: inline-block;
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 12px;
  background: ${({ theme }) => theme.colors.surfaceRaised};
  color: ${({ $state, theme }) => stateColor($state, theme)};
`;

export function formatDate(iso: string): string {
  return new Date(iso).toLocaleString('pt-BR', { dateStyle: 'short', timeStyle: 'short' });
}

export function TokenList({ tokens, onRevoke }: { tokens: PersonalToken[]; onRevoke: (token: PersonalToken) => void }) {
  if (tokens.length === 0) return <Muted>Nenhum token gerado.</Muted>;
  return (
    <Table>
      <thead>
        <tr>
          <th>Nome</th>
          <th>Escopo</th>
          <th>Prefixo</th>
          <th>Criado em</th>
          <th>Expira em</th>
          <th>Último uso</th>
          <th>Estado</th>
          <th aria-label="Ações" />
        </tr>
      </thead>
      <tbody>
        {tokens.map((token) => (
          <tr key={token.id}>
            <td>{token.name}</td>
            <td>{SCOPE_LABELS[token.scope]}</td>
            <td>
              <code>{token.token_prefix}…</code>
            </td>
            <td>{formatDate(token.created_at)}</td>
            <td>{token.expires_at ? formatDate(token.expires_at) : 'Nunca'}</td>
            <td>{token.last_used_at ? formatDate(token.last_used_at) : 'Nunca usado'}</td>
            <td>
              <Badge $state={token.state}>{STATE_LABELS[token.state]}</Badge>
            </td>
            <td>
              {token.state !== 'revoked' && (
                <Button type="button" $variant="danger" onClick={() => onRevoke(token)} aria-label={`Revogar ${token.name}`}>
                  <Ban size={14} /> Revogar
                </Button>
              )}
            </td>
          </tr>
        ))}
      </tbody>
    </Table>
  );
}

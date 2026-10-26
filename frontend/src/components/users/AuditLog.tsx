import { useState } from 'react';
import styled from 'styled-components';
import { useAuditEvents } from '../../hooks/useUsers';
import { LOGIN_ERRORS } from '../../pages/LoginPage';
import { errorMessage } from '../../services/api';
import { Button, ErrorText, Muted, Row } from '../../styles/ui';
import type { AuditEvent, AuditEventType, UserRef } from '../../types/api';
import { formatDate } from '../tokens/TokenList';
import { ROLE_LABELS } from './UserForm';

export const AUDIT_LABELS: Record<AuditEventType, string> = {
  login: 'Entrou',
  login_refused: 'Login recusado',
  logout: 'Saiu',
  account_linked: 'Vinculou a conta do GitHub',
  user_created: 'Cadastrou usuário',
  email_changed: 'Corrigiu email',
  role_changed: 'Alterou papel',
  user_disabled: 'Desativou usuário',
  user_reactivated: 'Reativou usuário',
  root_created: 'Criou o administrador inicial',
};

const PAGE_SIZE = 50;

const Table = styled.table`
  width: 100%;
  border-collapse: collapse;
  font-size: 13px;
  th, td {
    text-align: left;
    padding: 8px 10px;
    border-bottom: 1px solid ${({ theme }) => theme.colors.border};
  }
  th { color: ${({ theme }) => theme.colors.textMuted}; font-weight: 500; font-size: 12px; }
`;

function who(ref: UserRef | null): string {
  return ref ? (ref.github_login ?? ref.email) : '—';
}

function detail(event: AuditEvent): string {
  if (event.type === 'login_refused') {
    const reason = event.reason ? (LOGIN_ERRORS[event.reason] ?? event.reason) : '';
    return [event.github_login && `@${event.github_login}`, reason].filter(Boolean).join(' — ');
  }
  if (event.type === 'role_changed') {
    const to = event.details.to as keyof typeof ROLE_LABELS;
    return ROLE_LABELS[to] ?? String(event.details.to);
  }
  if (event.type === 'email_changed') return `${String(event.details.from)} → ${String(event.details.to)}`;
  return '';
}

/** Logins and user management, newest first (FR-024a). */
export function AuditLog() {
  const [offset, setOffset] = useState(0);
  const page = useAuditEvents(offset);
  if (page.isPending) return <Muted>Carregando…</Muted>;
  if (page.error) return <ErrorText role="alert">{errorMessage(page.error)}</ErrorText>;
  if (page.data.items.length === 0) return <Muted>Nenhum evento registrado.</Muted>;
  return (
    <>
      <Table aria-label="Auditoria">
        <thead>
          <tr>
            <th>Data</th>
            <th>Evento</th>
            <th>Quem</th>
            <th>Usuário afetado</th>
            <th>Detalhes</th>
          </tr>
        </thead>
        <tbody>
          {page.data.items.map((event) => (
            <tr key={event.id}>
              <td>{formatDate(event.created_at)}</td>
              <td>{AUDIT_LABELS[event.type] ?? event.type}</td>
              <td>{event.actor ? who(event.actor) : event.type === 'root_created' ? 'Sistema' : '—'}</td>
              <td>{who(event.target)}</td>
              <td>{detail(event)}</td>
            </tr>
          ))}
        </tbody>
      </Table>
      <Row $justify="flex-end">
        <Button type="button" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}>
          Mais recentes
        </Button>
        <Button
          type="button"
          disabled={page.data.next_offset === null}
          onClick={() => page.data.next_offset !== null && setOffset(page.data.next_offset)}
        >
          Mais antigos
        </Button>
      </Row>
    </>
  );
}

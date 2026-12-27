import { useState } from 'react';
import { ErrorText, Muted, PaginationBar, Table, TableContainer, Td, Th } from '../ui';
import { useAuditEvents } from '../../hooks/useUsers';
import { LOGIN_ERRORS } from '../../pages/LoginPage';
import { errorMessage } from '../../services/api';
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
  dispatch_access_denied: 'Disparo bloqueado (acesso negado)',
};

const PAGE_SIZE = 50;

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
  if (event.type === 'dispatch_access_denied') {
    const project = event.details.project_name ? String(event.details.project_name) : '';
    const repos = Array.isArray(event.details.repositories)
      ? (event.details.repositories as { label?: string; repo_url?: string }[])
          .map((r) => r.label ?? r.repo_url ?? '')
          .filter(Boolean)
          .join(', ')
      : '';
    const action = event.details.action ? String(event.details.action) : '';
    return [project, action && `(${action})`, repos && `— ${repos}`].filter(Boolean).join(' ');
  }
  return '';
}

/** Logins and user management, newest first (FR-024a). */
export function AuditLog() {
  const [offset, setOffset] = useState(0);
  const page = useAuditEvents(offset);
  if (page.isPending) return <Muted>Carregando…</Muted>;
  if (page.error) return <ErrorText role="alert">{errorMessage(page.error)}</ErrorText>;
  if (page.data.items.length === 0) return <Muted>Nenhum evento registrado.</Muted>;
  const pageIndex = Math.floor(offset / PAGE_SIZE);
  // The audit endpoint is cursor-based and has no total: infer one extra page while next_offset exists.
  const totalPages = page.data.next_offset === null ? pageIndex + 1 : pageIndex + 2;
  const totalItems = offset + page.data.items.length;
  return (
    <>
      <TableContainer>
        <Table aria-label="Auditoria">
          <thead>
            <tr>
              <Th>Data</Th>
              <Th>Evento</Th>
              <Th>Quem</Th>
              <Th>Usuário afetado</Th>
              <Th>Detalhes</Th>
            </tr>
          </thead>
          <tbody>
            {page.data.items.map((event) => (
              <tr key={event.id}>
                <Td>{formatDate(event.created_at)}</Td>
                <Td>{AUDIT_LABELS[event.type] ?? event.type}</Td>
                <Td>{event.actor ? who(event.actor) : event.type === 'root_created' ? 'Sistema' : '—'}</Td>
                <Td>{who(event.target)}</Td>
                <Td>{detail(event)}</Td>
              </tr>
            ))}
          </tbody>
        </Table>
      </TableContainer>
      <PaginationBar
        page={pageIndex}
        totalPages={totalPages}
        totalItems={totalItems}
        itemLabel="eventos"
        onPageChange={(nextPage) => {
          if (nextPage > pageIndex && page.data.next_offset !== null) setOffset(page.data.next_offset);
          else setOffset(Math.max(0, nextPage * PAGE_SIZE));
        }}
      />
    </>
  );
}

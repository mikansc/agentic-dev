import { Pencil, UserRound } from 'lucide-react';
import { useState } from 'react';
import styled, { type DefaultTheme } from 'styled-components';
import { useUserMutations } from '../../hooks/useUsers';
import { errorMessage } from '../../services/api';
import { Button, ErrorText, Input, Muted, Row } from '../../styles/ui';
import type { User, UserRole, UserStatus } from '../../types/api';
import { Modal } from '../layout/Modal';
import { formatDate } from '../tokens/TokenList';
import { ROLE_LABELS } from './UserForm';

export const STATUS_LABELS: Record<UserStatus, string> = {
  pending: 'Pendente',
  active: 'Ativo',
  disabled: 'Desativado',
};

function statusColor(status: UserStatus, theme: DefaultTheme): string {
  if (status === 'active') return theme.colors.success;
  if (status === 'pending') return theme.colors.warning;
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
  select {
    padding: 4px 6px;
    border-radius: ${({ theme }) => theme.radii.sm};
    border: 1px solid ${({ theme }) => theme.colors.border};
    background: ${({ theme }) => theme.colors.bg};
  }
`;

const Who = styled.div`
  display: flex;
  align-items: center;
  gap: 8px;
  img, .placeholder {
    width: 24px;
    height: 24px;
    border-radius: 50%;
    flex-shrink: 0;
  }
  .placeholder {
    display: inline-grid;
    place-items: center;
    background: ${({ theme }) => theme.colors.surfaceRaised};
    color: ${({ theme }) => theme.colors.textMuted};
  }
  div { display: flex; flex-direction: column; }
`;

const Badge = styled.span<{ $status: UserStatus }>`
  display: inline-block;
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 12px;
  background: ${({ theme }) => theme.colors.surfaceRaised};
  color: ${({ $status, theme }) => statusColor($status, theme)};
`;

const RootTag = styled.span`
  margin-left: 6px;
  padding: 1px 6px;
  border-radius: 999px;
  font-size: 11px;
  background: ${({ theme }) => theme.colors.primaryMuted};
  color: ${({ theme }) => theme.colors.primary};
`;

function EmailDialog({ user, onClose }: { user: User; onClose: () => void }) {
  const { update } = useUserMutations();
  const [email, setEmail] = useState(user.email);
  return (
    <Modal title="Corrigir email" onClose={onClose}>
      <Muted>O email só pode ser corrigido enquanto a pessoa ainda não entrou pela primeira vez.</Muted>
      <Input aria-label="Novo email" type="email" value={email} onChange={(event) => setEmail(event.target.value)} />
      {update.error && <ErrorText role="alert">{errorMessage(update.error)}</ErrorText>}
      <Row $justify="flex-end">
        <Button type="button" onClick={onClose}>
          Cancelar
        </Button>
        <Button
          type="button"
          $variant="primary"
          disabled={update.isPending || !email.trim()}
          onClick={() => update.mutate({ id: user.id, body: { email } }, { onSuccess: onClose })}
        >
          Salvar
        </Button>
      </Row>
    </Modal>
  );
}

function DeactivateDialog({ user, onClose }: { user: User; onClose: () => void }) {
  const { deactivate } = useUserMutations();
  return (
    <Modal title="Desativar usuário" onClose={onClose}>
      <Muted>
        Desativar {user.github_login ?? user.email}? A pessoa sai de todas as sessões e os tokens de acesso dela são
        revogados imediatamente.
      </Muted>
      {deactivate.error && <ErrorText role="alert">{errorMessage(deactivate.error)}</ErrorText>}
      <Row $justify="flex-end">
        <Button type="button" onClick={onClose}>
          Cancelar
        </Button>
        <Button
          type="button"
          $variant="danger"
          disabled={deactivate.isPending}
          onClick={() => deactivate.mutate(user, { onSuccess: onClose })}
        >
          Desativar
        </Button>
      </Row>
    </Modal>
  );
}

export function UsersTable({ users, currentUserId }: { users: User[]; currentUserId: string | undefined }) {
  const { update, reactivate } = useUserMutations();
  const [editing, setEditing] = useState<User | null>(null);
  const [deactivating, setDeactivating] = useState<User | null>(null);
  const failure = update.error ?? reactivate.error;

  return (
    <>
      {failure && <ErrorText role="alert">{errorMessage(failure)}</ErrorText>}
      <Table>
        <thead>
          <tr>
            <th>Usuário</th>
            <th>Email</th>
            <th>Papel</th>
            <th>Status</th>
            <th>Cadastrado por</th>
            <th>Último login</th>
            <th aria-label="Ações" />
          </tr>
        </thead>
        <tbody>
          {users.map((user) => (
            <tr key={user.id} aria-label={user.email}>
              <td>
                <Who>
                  {user.avatar_url ? (
                    <img src={user.avatar_url} alt="" />
                  ) : (
                    <span className="placeholder">
                      <UserRound size={14} aria-hidden />
                    </span>
                  )}
                  <div>
                    <span>
                      {user.name ?? user.github_login ?? '—'}
                      {user.is_root && <RootTag>root</RootTag>}
                    </span>
                    {user.github_login && <Muted>@{user.github_login}</Muted>}
                  </div>
                </Who>
              </td>
              <td>
                {user.email}
                {user.status === 'pending' && (
                  <Button
                    type="button"
                    $variant="ghost"
                    aria-label={`Corrigir email de ${user.email}`}
                    title="Corrigir email"
                    onClick={() => setEditing(user)}
                  >
                    <Pencil size={12} aria-hidden />
                  </Button>
                )}
              </td>
              <td>
                {user.is_root ? (
                  ROLE_LABELS[user.role]
                ) : (
                  <select
                    aria-label={`Papel de ${user.email}`}
                    value={user.role}
                    disabled={update.isPending}
                    onChange={(event) => update.mutate({ id: user.id, body: { role: event.target.value as UserRole } })}
                  >
                    <option value="member">{ROLE_LABELS.member}</option>
                    <option value="admin">{ROLE_LABELS.admin}</option>
                  </select>
                )}
              </td>
              <td>
                <Badge $status={user.status}>{STATUS_LABELS[user.status]}</Badge>
              </td>
              <td>{user.invited_by ? (user.invited_by.github_login ?? user.invited_by.email) : '—'}</td>
              <td>{user.last_login_at ? formatDate(user.last_login_at) : 'Nunca'}</td>
              <td>
                {user.status === 'disabled' ? (
                  <Button type="button" disabled={reactivate.isPending} onClick={() => reactivate.mutate(user)}>
                    Reativar
                  </Button>
                ) : (
                  !user.is_root &&
                  user.id !== currentUserId && (
                    <Button type="button" $variant="danger" onClick={() => setDeactivating(user)}>
                      Desativar
                    </Button>
                  )
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </Table>
      {editing && <EmailDialog user={editing} onClose={() => setEditing(null)} />}
      {deactivating && <DeactivateDialog user={deactivating} onClose={() => setDeactivating(null)} />}
    </>
  );
}

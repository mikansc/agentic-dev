import { Pencil, UserRound } from 'lucide-react';
import { useState } from 'react';
import styled from 'styled-components';
import {
  Avatar,
  Badge,
  Button,
  ConfirmDialog,
  EmptyState,
  ErrorText,
  Input,
  Modal,
  Muted,
  Row,
  Select,
  Table,
  TableContainer,
  Td,
  Th,
} from '../../components/ui';
import { useUserMutations } from '../../hooks/useUsers';
import { errorMessage } from '../../services/api';
import type { User, UserRole, UserStatus } from '../../types/api';
import { formatDate } from '../tokens/TokenList';
import { ROLE_LABELS } from './UserForm';

export const STATUS_LABELS: Record<UserStatus, string> = {
  pending: 'Pendente',
  active: 'Ativo',
  disabled: 'Desativado',
};

function statusTone(status: UserStatus): 'success' | 'warning' | 'neutral' {
  if (status === 'active') return 'success';
  if (status === 'pending') return 'warning';
  return 'neutral';
}

const Who = styled.div`
  display: flex;
  align-items: center;
  gap: 8px;
  div { display: flex; flex-direction: column; }
`;

function EmailDialog({ user, onClose }: { user: User; onClose: () => void }) {
  const { update } = useUserMutations();
  const [email, setEmail] = useState(user.email);
  return (
    <Modal title="Corrigir email" onClose={onClose} $size="sm">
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
    <ConfirmDialog
      title="Desativar usuário"
      message={`Desativar ${user.github_login ?? user.email}? A pessoa sai de todas as sessões e os tokens de acesso dela são revogados imediatamente.`}
      confirmLabel="Desativar"
      danger
      pending={deactivate.isPending}
      error={deactivate.error ? errorMessage(deactivate.error) : null}
      onConfirm={() => deactivate.mutate(user, { onSuccess: onClose })}
      onCancel={onClose}
    />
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
      {users.length === 0 ? (
        <EmptyState
          title="Nenhum usuário cadastrado"
          description="Cadastre a primeira pessoa pelo email do GitHub usado por ela."
          icon={<UserRound size={20} aria-hidden />}
        />
      ) : (
        <TableContainer>
          <Table>
            <thead>
              <tr>
                <Th>Usuário</Th>
                <Th>Email</Th>
                <Th>Papel</Th>
                <Th>Status</Th>
                <Th>Cadastrado por</Th>
                <Th>Último login</Th>
                <Th aria-label="Ações" />
              </tr>
            </thead>
            <tbody>
              {users.map((user) => (
                <tr key={user.id} aria-label={user.email}>
                  <Td>
                    <Who>
                      <Avatar src={user.avatar_url} alt={user.name ?? user.github_login ?? ''} $size="sm" />
                      <div>
                        <span>
                          {user.name ?? user.github_login ?? '—'}
                          {user.is_root && (
                            <Badge $tone="primary" style={{ marginLeft: 6 }}>
                              root
                            </Badge>
                          )}
                        </span>
                        {user.github_login && <Muted>@{user.github_login}</Muted>}
                      </div>
                    </Who>
                  </Td>
                  <Td>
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
                  </Td>
                  <Td>
                    {user.is_root ? (
                      ROLE_LABELS[user.role]
                    ) : (
                      <Select
                        $size="sm"
                        aria-label={`Papel de ${user.email}`}
                        value={user.role}
                        disabled={update.isPending}
                        onChange={(event) => update.mutate({ id: user.id, body: { role: event.target.value as UserRole } })}
                      >
                        <option value="member">{ROLE_LABELS.member}</option>
                        <option value="admin">{ROLE_LABELS.admin}</option>
                      </Select>
                    )}
                  </Td>
                  <Td>
                    <Badge $tone={statusTone(user.status)}>{STATUS_LABELS[user.status]}</Badge>
                  </Td>
                  <Td>{user.invited_by ? (user.invited_by.github_login ?? user.invited_by.email) : '—'}</Td>
                  <Td>{user.last_login_at ? formatDate(user.last_login_at) : 'Nunca'}</Td>
                  <Td>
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
                  </Td>
                </tr>
              ))}
            </tbody>
          </Table>
        </TableContainer>
      )}
      {editing && <EmailDialog user={editing} onClose={() => setEditing(null)} />}
      {deactivating && <DeactivateDialog user={deactivating} onClose={() => setDeactivating(null)} />}
    </>
  );
}

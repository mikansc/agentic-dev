import styled from 'styled-components';
import { AuditLog } from '../components/users/AuditLog';
import { UserForm } from '../components/users/UserForm';
import { UsersTable } from '../components/users/UsersTable';
import { ErrorText, Muted, PageHeader, Panel, Tabs } from '../components/ui';
import { useDocumentTitle } from '../hooks/useDocumentTitle';
import { usePermissions } from '../hooks/usePermissions';
import { useUsers } from '../hooks/useUsers';
import { USERS_LABEL } from '../routes/paths';
import { errorMessage } from '../services/api';

const Section = styled(Panel)`
  display: flex;
  flex-direction: column;
  gap: ${({ theme }) => theme.space(3)};
  h2 { margin: 0; font-size: 15px; }
`;

function UsersTab({ currentUserId }: { currentUserId: string | undefined }) {
  const users = useUsers();
  return (
    <>
      <Section>
        <h2>Cadastrar usuário</h2>
        <UserForm />
      </Section>
      {users.isPending && <Muted>Carregando…</Muted>}
      {users.error && <ErrorText role="alert">{errorMessage(users.error)}</ErrorText>}
      {users.data && <UsersTable users={users.data} currentUserId={currentUserId} />}
    </>
  );
}

export function UsersPage() {
  useDocumentTitle(USERS_LABEL);
  const { me, can } = usePermissions();
  return (
    <>
      <PageHeader
        title={USERS_LABEL}
        description="Quem pode entrar nesta instância. As pessoas entram com a conta do GitHub do email cadastrado."
      />
      {!me ? (
        <Muted>Carregando…</Muted>
      ) : !can('users.manage') ? (
        <ErrorText role="alert">Apenas administradores podem gerenciar usuários.</ErrorText>
      ) : (
        <Tabs
          label="Usuários e auditoria"
          panelId="users-page"
          tabs={[
            { id: 'users', label: 'Usuários', content: <UsersTab currentUserId={me.id} /> },
            { id: 'audit', label: 'Auditoria', content: <AuditLog /> },
          ]}
        />
      )}
    </>
  );
}

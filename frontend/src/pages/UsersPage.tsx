import { useState } from 'react';
import styled from 'styled-components';
import { AuditLog } from '../components/users/AuditLog';
import { UserForm } from '../components/users/UserForm';
import { UsersTable } from '../components/users/UsersTable';
import { useDocumentTitle } from '../hooks/useDocumentTitle';
import { usePermissions } from '../hooks/usePermissions';
import { useUsers } from '../hooks/useUsers';
import { USERS_LABEL } from '../routes/paths';
import { errorMessage } from '../services/api';
import { Button, ErrorText, Muted, Panel, Row } from '../styles/ui';

const Header = styled.header`
  display: flex;
  flex-direction: column;
  gap: 4px;
  h1 { margin: 0; font-size: 20px; }
`;

const Section = styled(Panel)`
  display: flex;
  flex-direction: column;
  gap: ${({ theme }) => theme.space(3)};
  h2 { margin: 0; font-size: 15px; }
`;

type Tab = 'users' | 'audit';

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
  const [tab, setTab] = useState<Tab>('users');
  return (
    <>
      <Header>
        <h1>{USERS_LABEL}</h1>
        <Muted>Quem pode entrar nesta instância. As pessoas entram com a conta do GitHub do email cadastrado.</Muted>
      </Header>
      {!me ? (
        <Muted>Carregando…</Muted>
      ) : !can('users.manage') ? (
        <ErrorText role="alert">Apenas administradores podem gerenciar usuários.</ErrorText>
      ) : (
        <>
          <Row role="tablist">
            <Button
              type="button"
              role="tab"
              aria-selected={tab === 'users'}
              $variant={tab === 'users' ? 'primary' : undefined}
              onClick={() => setTab('users')}
            >
              Usuários
            </Button>
            <Button
              type="button"
              role="tab"
              aria-selected={tab === 'audit'}
              $variant={tab === 'audit' ? 'primary' : undefined}
              onClick={() => setTab('audit')}
            >
              Auditoria
            </Button>
          </Row>
          {tab === 'users' ? <UsersTab currentUserId={me.id} /> : <AuditLog />}
        </>
      )}
    </>
  );
}

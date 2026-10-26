import { Users } from 'lucide-react';
import { Link } from 'react-router';
import styled from 'styled-components';
import { GlobalSettingsForm } from '../components/settings/GlobalSettingsForm';
import { useAppSettings } from '../hooks/useAppSettings';
import { useDocumentTitle } from '../hooks/useDocumentTitle';
import { usePermissions } from '../hooks/usePermissions';
import { GLOBAL_SETTINGS_LABEL, USERS_LABEL, USERS_PATH } from '../routes/paths';
import { errorMessage } from '../services/api';
import { ErrorText, Muted } from '../styles/ui';

const Header = styled.header`
  display: flex;
  flex-direction: column;
  gap: 4px;
  h1 { margin: 0; font-size: 20px; }
`;

const UsersLink = styled(Link)`
  display: inline-flex;
  align-items: center;
  gap: 6px;
  margin-top: 4px;
  font-size: 13px;
  color: ${({ theme }) => theme.colors.primary};
`;

export function GlobalSettingsPage() {
  useDocumentTitle(GLOBAL_SETTINGS_LABEL);
  const settings = useAppSettings();
  const { can } = usePermissions();
  return (
    <>
      <Header>
        <h1>{GLOBAL_SETTINGS_LABEL}</h1>
        <Muted>Estas configurações valem para toda a aplicação, não para um projeto específico.</Muted>
        {can('users.manage') && (
          <UsersLink to={USERS_PATH}>
            <Users size={14} aria-hidden /> {USERS_LABEL}: quem pode entrar e a auditoria
          </UsersLink>
        )}
      </Header>
      {settings.isPending && <Muted>Carregando…</Muted>}
      {settings.error && <ErrorText role="alert">{errorMessage(settings.error)}</ErrorText>}
      {/* Rendered only once loaded: the form initialises its state from the values. */}
      {settings.data && <GlobalSettingsForm settings={settings.data} />}
    </>
  );
}

import styled from 'styled-components';
import { GlobalSettingsForm } from '../components/settings/GlobalSettingsForm';
import { ProviderProfilesSection } from '../components/settings/ProviderProfilesSection';
import { useAppSettings } from '../hooks/useAppSettings';
import { useDocumentTitle } from '../hooks/useDocumentTitle';
import { usePermissions } from '../hooks/usePermissions';
import { GLOBAL_SETTINGS_LABEL } from '../routes/paths';
import { errorMessage } from '../services/api';
import { ErrorText, Muted } from '../styles/ui';

const Header = styled.header`
  display: flex;
  flex-direction: column;
  gap: 4px;
  h1 { margin: 0; font-size: 20px; }
`;

export function GlobalSettingsPage() {
  useDocumentTitle(GLOBAL_SETTINGS_LABEL);
  const settings = useAppSettings();
  const canManage = usePermissions().can('settings.manage');
  return (
    <>
      <Header>
        <h1>{GLOBAL_SETTINGS_LABEL}</h1>
        <Muted>Estas configurações valem para toda a aplicação, não para um projeto específico.</Muted>
      </Header>
      {settings.isPending && <Muted>Carregando…</Muted>}
      {settings.error && <ErrorText role="alert">{errorMessage(settings.error)}</ErrorText>}
      {/* Rendered only once loaded: the form initialises its state from the values. */}
      {settings.data && <GlobalSettingsForm settings={settings.data} />}
      {/* The API refuses profiles to anyone without settings.manage, the listing included. */}
      {canManage && <ProviderProfilesSection />}
    </>
  );
}

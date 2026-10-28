import styled from 'styled-components';
import { GlobalSettingsForm } from '../components/settings/GlobalSettingsForm';
import { useAppSettings } from '../hooks/useAppSettings';
import { useDocumentTitle } from '../hooks/useDocumentTitle';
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
    </>
  );
}

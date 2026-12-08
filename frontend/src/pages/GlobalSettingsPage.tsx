import { GlobalSettingsForm } from '../components/settings/GlobalSettingsForm';
import { ProviderProfilesSection } from '../components/settings/ProviderProfilesSection';
import { ErrorText, Muted, PageHeader } from '../components/ui';
import { useAppSettings } from '../hooks/useAppSettings';
import { useDocumentTitle } from '../hooks/useDocumentTitle';
import { usePermissions } from '../hooks/usePermissions';
import { GLOBAL_SETTINGS_LABEL } from '../routes/paths';
import { errorMessage } from '../services/api';

export function GlobalSettingsPage() {
  useDocumentTitle(GLOBAL_SETTINGS_LABEL);
  const settings = useAppSettings();
  const canManage = usePermissions().can('settings.manage');
  return (
    <>
      <PageHeader
        title={GLOBAL_SETTINGS_LABEL}
        description="Estas configurações valem para toda a aplicação, não para um projeto específico."
      />
      {settings.isPending && <Muted>Carregando…</Muted>}
      {settings.error && <ErrorText role="alert">{errorMessage(settings.error)}</ErrorText>}
      {/* Rendered only once loaded: the form initialises its state from the values. */}
      {settings.data && <GlobalSettingsForm settings={settings.data} />}
      {/* The API refuses profiles to anyone without settings.manage, the listing included. */}
      {canManage && <ProviderProfilesSection />}
    </>
  );
}

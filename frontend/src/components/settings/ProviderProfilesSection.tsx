import { Plus } from 'lucide-react';
import { useState } from 'react';
import { useProviderProfiles } from '../../hooks/useProviderProfiles';
import { errorMessage } from '../../services/api';
import { Button, ErrorText, Muted, Panel, SectionHeader, Stack } from '../ui';
import { ProviderProfileFormDialog } from './ProviderProfileFormDialog';
import { ProviderProfileList } from './ProviderProfileList';

/** Provider profiles of the instance: an endpoint plus a token that models run against. For who has `settings.manage`. */
export function ProviderProfilesSection() {
  const profiles = useProviderProfiles();
  const [creating, setCreating] = useState(false);
  return (
    <Panel>
      <Stack $gap={2}>
        <SectionHeader
          title="Perfis de provedor"
          actions={
            <Button type="button" $variant="primary" onClick={() => setCreating(true)}>
              <Plus size={14} /> Novo perfil
            </Button>
          }
        />
        <Muted>Cada perfil guarda a URL de um provedor e o token, que fica criptografado e nunca é exibido.</Muted>
        {profiles.isPending && <Muted>Carregando…</Muted>}
        {profiles.error && <ErrorText role="alert">{errorMessage(profiles.error)}</ErrorText>}
        {profiles.data && <ProviderProfileList profiles={profiles.data} />}
      </Stack>
      {creating && <ProviderProfileFormDialog profile={null} onClose={() => setCreating(false)} />}
    </Panel>
  );
}

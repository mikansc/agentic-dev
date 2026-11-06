import { Plus } from 'lucide-react';
import { useState } from 'react';
import styled from 'styled-components';
import { useProviderProfiles } from '../../hooks/useProviderProfiles';
import { errorMessage } from '../../services/api';
import { Button, ErrorText, Muted, Row } from '../../styles/ui';
import { ProviderProfileFormDialog } from './ProviderProfileFormDialog';
import { ProviderProfileList } from './ProviderProfileList';

const Section = styled.section`
  display: flex;
  flex-direction: column;
  gap: ${({ theme }) => theme.space(2)};
  h2 { margin: 0; font-size: 16px; }
`;

/** Provider profiles of the instance: an endpoint plus a token that models run against. For who has `settings.manage`. */
export function ProviderProfilesSection() {
  const profiles = useProviderProfiles();
  const [creating, setCreating] = useState(false);
  return (
    <Section aria-labelledby="provider-profiles-title">
      <Row $justify="space-between">
        <h2 id="provider-profiles-title">Perfis de provedor</h2>
        <Button type="button" $variant="primary" onClick={() => setCreating(true)}>
          <Plus size={14} /> Novo perfil
        </Button>
      </Row>
      <Muted>Cada perfil guarda a URL de um provedor e o token, que fica criptografado e nunca é exibido.</Muted>
      {profiles.isPending && <Muted>Carregando…</Muted>}
      {profiles.error && <ErrorText role="alert">{errorMessage(profiles.error)}</ErrorText>}
      {profiles.data && <ProviderProfileList profiles={profiles.data} />}
      {creating && <ProviderProfileFormDialog profile={null} onClose={() => setCreating(false)} />}
    </Section>
  );
}

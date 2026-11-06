import { useMutation, useQueryClient } from '@tanstack/react-query';
import { Trash2 } from 'lucide-react';
import styled from 'styled-components';
import { invalidateProviderProfiles } from '../../hooks/useProviderProfiles';
import { api } from '../../services/api';
import { Button, ErrorText, Muted, Row } from '../../styles/ui';
import type { ProviderProfile, ProviderProfileModelRef } from '../../types/api';
import { Modal } from '../layout/Modal';
import { profileDeleteError, profileInUseModels } from './providerRules';

const List = styled.ul`
  margin: 0;
  padding-left: 20px;
  font-size: 13px;
  code { font-family: ${({ theme }) => theme.font.mono}; font-size: 12px; }
`;

/** Deletes a profile. A 409 keeps it and lists the models that use it, which must be unlinked first (D3). */
export function ProviderProfileDeleteDialog({ profile, onClose }: { profile: ProviderProfile; onClose: () => void }) {
  const queryClient = useQueryClient();
  const remove = useMutation({
    mutationFn: () => api.deleteProviderProfile(profile.id),
    onSuccess: () => {
      invalidateProviderProfiles(queryClient);
      onClose();
    },
  });
  const models: ProviderProfileModelRef[] = remove.error ? profileInUseModels(remove.error) : [];
  const blocked = models.length > 0;

  return (
    <Modal title={`Excluir "${profile.name}"`} onClose={onClose}>
      {!blocked && <Muted style={{ fontSize: 13 }}>O perfil e o token salvo serão removidos. Esta ação não pode ser desfeita.</Muted>}
      {remove.error && <ErrorText role="alert">{profileDeleteError(remove.error)}</ErrorText>}
      {blocked && (
        <List aria-label="Modelos que usam o perfil">
          {models.map((model) => (
            <li key={model.id}>
              {model.title} (<code>{model.identifier}</code>)
            </li>
          ))}
        </List>
      )}
      <Row $justify="flex-end">
        <Button type="button" onClick={onClose}>
          {blocked ? 'Entendi' : 'Cancelar'}
        </Button>
        {!blocked && (
          <Button type="button" $variant="danger" disabled={remove.isPending} onClick={() => remove.mutate()}>
            <Trash2 size={14} /> Excluir
          </Button>
        )}
      </Row>
    </Modal>
  );
}

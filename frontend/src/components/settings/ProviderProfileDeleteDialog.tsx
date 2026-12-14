import { useMutation, useQueryClient } from '@tanstack/react-query';
import { Trash2 } from 'lucide-react';
import { invalidateProviderProfiles } from '../../hooks/useProviderProfiles';
import { api } from '../../services/api';
import type { ProviderProfile, ProviderProfileModelRef } from '../../types/api';
import { BulletList, InlineCode, Text, TypedConfirmDialog } from '../ui';
import { profileDeleteError, profileInUseModels } from './providerRules';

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
    <TypedConfirmDialog
      title={`Excluir "${profile.name}"`}
      description="O perfil e o token salvo serão removidos. Esta ação não pode ser desfeita."
      expectedText={blocked ? null : profile.name}
      inputLabel="Digite o nome do perfil para confirmar"
      confirmLabel="Excluir"
      confirmIcon={<Trash2 size={14} />}
      onConfirm={() => remove.mutate()}
      onCancel={onClose}
      pending={remove.isPending}
      error={remove.error && !blocked ? profileDeleteError(remove.error) : null}
      blockedMessage={blocked ? profileDeleteError(remove.error) : undefined}
    >
      {blocked && (
        <BulletList aria-label="Modelos que usam o perfil">
          {models.map((model) => (
            <Text as="li" key={model.id}>
              {model.title} (<InlineCode>{model.identifier}</InlineCode>)
            </Text>
          ))}
        </BulletList>
      )}
    </TypedConfirmDialog>
  );
}

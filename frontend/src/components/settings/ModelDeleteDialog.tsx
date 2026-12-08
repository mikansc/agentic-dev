import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Trash2 } from 'lucide-react';
import { useState } from 'react';
import { invalidateModelQueries } from '../../hooks/useModels';
import { queryKeys } from '../../hooks/useWebSocket';
import { api, errorField, errorMessage } from '../../services/api';
import type { CatalogModel, CatalogModelUsage } from '../../types/api';
import { Button, ConfirmDialog, ErrorText, Muted, Modal, Row, TypedConfirmDialog } from '../ui';
import { modelDeleteError, usageSummary } from './modelRules';
import { ModelUsageList } from './ModelUsageList';

/**
 * Deletes a model: a plain confirmation when unused, the title typed when in use, as `DeleteDialog` does for epics.
 * The flow follows the usage read when opening, or the one the API answers with if a usage came up since.
 */
export function ModelDeleteDialog({ model, onClose }: { model: CatalogModel; onClose: () => void }) {
  const queryClient = useQueryClient();
  const [usedInSettings, setUsedInSettings] = useState(Boolean(model.used_in_settings));
  const usageKey = queryKeys.modelUsage(model.id);
  // Never from a cache or `usage_count`: each opening reads what is true now.
  const usage = useQuery({ queryKey: usageKey, queryFn: () => api.getModelUsage(model.id), gcTime: 0 });
  const usages = usage.data;
  const hasAgentUsages = Boolean(usages && usages.length > 0);
  const inUse = usages !== undefined && (hasAgentUsages || usedInSettings);

  const remove = useMutation({
    mutationFn: (confirmTitle: string | undefined) => api.deleteModel(model.id, confirmTitle),
    onSuccess: () => {
      invalidateModelQueries(queryClient);
      void queryClient.invalidateQueries({ queryKey: queryKeys.appSettings });
      onClose();
    },
    onError: (error) => {
      const current = errorField<CatalogModelUsage[]>(error, 'usages');
      if (current) queryClient.setQueryData(usageKey, current);
      const settingsUse = errorField<boolean>(error, 'used_in_settings');
      if (settingsUse !== undefined) setUsedInSettings(settingsUse);
    },
  });
  const failure = remove.error ? modelDeleteError(remove.error) : null;

  if (usage.isPending || usage.error || usages === undefined) {
    return (
      <Modal title={`Excluir "${model.title}"`} onClose={onClose} $size="sm">
        {usage.isPending && <Muted>Carregando…</Muted>}
        {usage.error && (
          <ErrorText role="alert">Não foi possível consultar os agentes afetados: {errorMessage(usage.error)}</ErrorText>
        )}
        <Row $justify="flex-end">
          <Button type="button" onClick={onClose}>
            Cancelar
          </Button>
        </Row>
      </Modal>
    );
  }

  if (!inUse) {
    return (
      <ConfirmDialog
        title={`Excluir "${model.title}"`}
        message="Nenhum agente usa este modelo. Ele será removido do catálogo."
        confirmLabel="Excluir"
        danger
        pending={remove.isPending}
        error={failure}
        confirmIcon={<Trash2 size={14} />}
        onConfirm={() => remove.mutate(undefined)}
        onCancel={onClose}
      />
    );
  }

  return (
    <TypedConfirmDialog
      title={`Excluir "${model.title}"`}
      expectedText={model.title}
      inputLabel="Digite o título do modelo para confirmar"
      confirmLabel="Excluir definitivamente"
      confirmIcon={<Trash2 size={14} />}
      onConfirm={(typed) => remove.mutate(typed)}
      onCancel={onClose}
      pending={remove.isPending}
      error={failure}
    >
      {hasAgentUsages && usages && (
        <>
          <ErrorText as="p">
            A exclusão afeta {usageSummary(usages)}: eles voltam ao modelo padrão e têm a versão incrementada.
          </ErrorText>
          <ModelUsageList usages={usages} />
        </>
      )}
      {usedInSettings && (
        <ErrorText as="p">
          Este modelo está selecionado como modelo padrão nas Configurações da instância e essa seleção voltará para
          &quot;Sem modelo padrão&quot;.
        </ErrorText>
      )}
    </TypedConfirmDialog>
  );
}

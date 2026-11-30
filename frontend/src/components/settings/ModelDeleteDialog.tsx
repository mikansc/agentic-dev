import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Trash2 } from 'lucide-react';
import { useState, type FormEvent } from 'react';
import { invalidateModelQueries } from '../../hooks/useModels';
import { queryKeys } from '../../hooks/useWebSocket';
import { api, errorField, errorMessage } from '../../services/api';
import { Button, ErrorText, Input, Label, Muted, Row } from '../../styles/ui';
import type { CatalogModel, CatalogModelUsage } from '../../types/api';
import { Modal } from '../layout/Modal';
import { modelDeleteError, usageSummary } from './modelRules';
import { ModelUsageList } from './ModelUsageList';

/**
 * Deletes a model: a plain confirmation when unused, the title typed when in use, as `DeleteDialog` does for epics.
 * The flow follows the usage read when opening, or the one the API answers with if a usage came up since.
 */
export function ModelDeleteDialog({ model, onClose }: { model: CatalogModel; onClose: () => void }) {
  const queryClient = useQueryClient();
  const [typed, setTyped] = useState('');
  const [usedInSettings, setUsedInSettings] = useState(Boolean(model.used_in_settings));
  const usageKey = queryKeys.modelUsage(model.id);
  // Never from a cache or `usage_count`: each opening reads what is true now.
  const usage = useQuery({ queryKey: usageKey, queryFn: () => api.getModelUsage(model.id), gcTime: 0 });
  const usages = usage.data;
  const hasAgentUsages = Boolean(usages && usages.length > 0);
  const inUse = usages !== undefined && (hasAgentUsages || usedInSettings);
  const matches = typed.trim() === model.title;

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
  const failure = remove.error && <ErrorText role="alert">{modelDeleteError(remove.error)}</ErrorText>;

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (matches && !remove.isPending) remove.mutate(typed);
  };

  return (
    <Modal title={`Excluir "${model.title}"`} onClose={onClose}>
      {usage.isPending && <Muted>Carregando…</Muted>}
      {usage.error && (
        <ErrorText role="alert">Não foi possível consultar os agentes afetados: {errorMessage(usage.error)}</ErrorText>
      )}
      {usages?.length === 0 && !usedInSettings && (
        <Muted style={{ fontSize: 13 }}>Nenhum agente usa este modelo. Ele será removido do catálogo.</Muted>
      )}
      {inUse ? (
        <form onSubmit={submit} style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
          {usages && usages.length > 0 && (
            <>
              <ErrorText as="p">
                A exclusão afeta {usageSummary(usages)}: eles voltam ao modelo padrão e têm a versão incrementada.
              </ErrorText>
              <ModelUsageList usages={usages} />
            </>
          )}
          {usedInSettings && (
            <ErrorText as="p">
              Este modelo está selecionado como modelo padrão nas Configurações da instância e essa seleção voltará
              para &quot;Sem modelo padrão&quot;.
            </ErrorText>
          )}
          <Label>
            Digite o título do modelo para confirmar
            <Input value={typed} onChange={(e) => setTyped(e.target.value)} placeholder={model.title} autoFocus />
          </Label>
          <Muted>{model.title}</Muted>
          {failure}
          <Row $justify="flex-end">
            <Button type="button" onClick={onClose}>
              Cancelar
            </Button>
            <Button $variant="danger" type="submit" disabled={!matches || remove.isPending}>
              <Trash2 size={14} /> Excluir definitivamente
            </Button>
          </Row>
        </form>
      ) : (
        <>
          {failure}
          <Row $justify="flex-end">
            <Button type="button" onClick={onClose}>
              Cancelar
            </Button>
            {usages && (
              <Button type="button" $variant="danger" disabled={remove.isPending} onClick={() => remove.mutate(undefined)}>
                <Trash2 size={14} /> Excluir
              </Button>
            )}
          </Row>
        </>
      )}
    </Modal>
  );
}

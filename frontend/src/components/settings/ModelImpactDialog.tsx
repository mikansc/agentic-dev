import { ConfirmDialog, Muted } from '../ui';
import type { CatalogModelUsage } from '../../types/api';
import { usageRoleLabel, usageSummary } from './modelRules';
import { ModelUsageList } from './ModelUsageList';

interface Props {
  title: string;
  /** The new identifier, or null when only the provider profile changes. */
  identifier: string | null;
  usages: CatalogModelUsage[];
  pending: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}

/** Who a new identifier or provider profile reaches, shown before saving it. Stacked over the form, so cancelling keeps what was typed. */
export function ModelImpactDialog({ title, identifier, usages, pending, onConfirm, onCancel }: Props) {
  return (
    <ConfirmDialog
      title={identifier === null ? `Alterar o perfil de provedor de "${title}"` : `Alterar o identificador de "${title}"`}
      message={`Esta alteração afeta ${usageSummary(usages)}.`}
      confirmLabel="Confirmar alteração"
      pending={pending}
      onConfirm={onConfirm}
      onCancel={onCancel}
    >
      <ModelUsageList usages={usages} />
      <Muted>
        Os agentes que usam este modelo {usageRoleLabel(usages)}{' '}
        {identifier === null
          ? 'passam a executar com o novo perfil de provedor nas próximas execuções e têm a versão incrementada.'
          : `passam a usar o identificador ${identifier} nas próximas execuções e têm a versão incrementada.`}
      </Muted>
    </ConfirmDialog>
  );
}

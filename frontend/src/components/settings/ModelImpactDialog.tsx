import { Button, Muted, Row } from '../../styles/ui';
import type { CatalogModelUsage } from '../../types/api';
import { Modal } from '../layout/Modal';
import { usageSummary } from './modelRules';
import { ModelUsageList } from './ModelUsageList';

interface Props {
  title: string;
  identifier: string;
  usages: CatalogModelUsage[];
  pending: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}

/** Who a new identifier reaches, shown before saving it. Stacked over the form, so cancelling keeps what was typed. */
export function ModelImpactDialog({ title, identifier, usages, pending, onConfirm, onCancel }: Props) {
  return (
    <Modal title={`Alterar o identificador de "${title}"`} onClose={onCancel}>
      <p style={{ margin: 0, fontSize: 13 }}>Esta alteração afeta {usageSummary(usages)}.</p>
      <ModelUsageList usages={usages} />
      <Muted>
        Os agentes passam a usar o identificador {identifier} nas próximas execuções e têm a versão incrementada.
      </Muted>
      <Row $justify="flex-end">
        <Button type="button" onClick={onCancel} disabled={pending}>
          Cancelar
        </Button>
        <Button type="button" $variant="primary" onClick={onConfirm} disabled={pending}>
          Confirmar alteração
        </Button>
      </Row>
    </Modal>
  );
}

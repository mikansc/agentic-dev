import { useSortable } from '@dnd-kit/sortable';
import { CSS } from '@dnd-kit/utilities';
import { ExternalLink, GripVertical, Trash2 } from 'lucide-react';
import styled from 'styled-components';
import { modelLabel, type Agent } from '../../types/api';
import { Button, DragHandle, InsetCard, Muted, Notice, Row, Select, Text } from '../ui';
import { CanWriteBadge } from '../agents/AgentCatalog';
import { formatManifestSummary } from '../agents/contextManifest';
import { GlobalBadge, agentOptionLabel } from '../agents/GlobalBadge';

export interface StepDraft {
  uid: string;
  agent_id: string;
  /** Alertas do manifesto do agente neste passo; só leitura, vêm do servidor (epic 04edd5a0, D20). */
  warnings?: string[];
}

interface Props {
  step: StepDraft;
  index: number;
  agents: Agent[];
  onChange: (step: StepDraft) => void;
  onRemove: () => void;
  onOpenAgent: () => void;
  disabled?: boolean;
}

const StepIndex = styled(Text)`
  min-width: 18px;
`;

const AgentSelectBox = styled.div`
  flex: 1;
  min-width: 0;
`;

const StepMetaRow = styled(Row)`
  padding-left: ${({ theme }) => theme.space(10)};
`;

export function StepEditor({ step, index, agents, onChange, onRemove, onOpenAgent, disabled = false }: Props) {
  const { attributes, listeners, setNodeRef, transform, transition } = useSortable({ id: step.uid, disabled });
  const agent = agents.find((a) => a.id === step.agent_id);
  const label = agent?.name ?? 'agente';

  return (
    <InsetCard
      as="li"
      ref={setNodeRef}
      $gap={1}
      $padding={2}
      $radius="sm"
      style={{ transform: CSS.Transform.toString(transform), transition }}
    >
      <Row $gap={1} $wrap={false}>
        <DragHandle as="span" {...attributes} {...listeners} aria-label={`Reordenar ${label}`}>
          <GripVertical size={14} />
        </DragHandle>
        <StepIndex $size="xs" $tone="muted" $numeric>
          {index + 1}.
        </StepIndex>
        <AgentSelectBox>
          <Select
            $fullWidth
            aria-label={`Agente do passo ${index + 1}`}
            disabled={disabled}
            value={agent ? step.agent_id : ''}
            onChange={(e) => onChange({ ...step, agent_id: e.target.value, warnings: undefined })}
          >
            {!agent && (
              <option value="" disabled>
                Agente removido — escolha outro
              </option>
            )}
            {agents.map((a) => (
              <option key={a.id} value={a.id}>
                {agentOptionLabel(a)}
              </option>
            ))}
          </Select>
        </AgentSelectBox>
        <Button $variant="ghost" type="button" onClick={onOpenAgent} aria-label={`Abrir ${label}`} title="Abrir em Propriedades → Agentes">
          <ExternalLink size={14} />
        </Button>
        <Button $variant="ghost" type="button" onClick={onRemove} disabled={disabled} aria-label={`Remover ${label}`}>
          <Trash2 size={14} />
        </Button>
      </Row>
      <StepMetaRow $gap={2}>
        {agent && (
          <Muted>
            {modelLabel(agent.model)}
            {agent.skills.length > 0 && ` · ${agent.skills.join(', ')}`}
          </Muted>
        )}
        {agent?.is_global && <GlobalBadge />}
        {agent?.can_write && <CanWriteBadge />}
      </StepMetaRow>
      {agent && (
        <StepMetaRow $gap={2}>
          <Muted>{formatManifestSummary(agent.context_manifest)}</Muted>
        </StepMetaRow>
      )}
      {step.warnings?.map((message, i) => (
        <Notice key={`${i}-${message}`} $tone="warning">
          {message}
        </Notice>
      ))}
    </InsetCard>
  );
}

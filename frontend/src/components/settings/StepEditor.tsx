import { useSortable } from '@dnd-kit/sortable';
import { CSS } from '@dnd-kit/utilities';
import { ExternalLink, GripVertical, Link2, Trash2 } from 'lucide-react';
import styled from 'styled-components';
import { Button, Muted } from '../../styles/ui';
import { modelLabel, type Agent } from '../../types/api';
import { CanWriteBadge } from '../agents/AgentCatalog';

const Item = styled.li`
  list-style: none;
  border: 1px solid ${({ theme }) => theme.colors.border};
  border-radius: ${({ theme }) => theme.radii.sm};
  background: ${({ theme }) => theme.colors.surfaceRaised};
  padding: 6px 8px;
  display: flex;
  flex-direction: column;
  gap: 4px;
`;

const Head = styled.div`
  display: flex;
  align-items: center;
  gap: 6px;
`;

const Handle = styled.span`
  cursor: grab;
  color: ${({ theme }) => theme.colors.textMuted};
  display: inline-flex;
  touch-action: none;
`;

const Order = styled.span`
  font-size: 11px;
  color: ${({ theme }) => theme.colors.textMuted};
  min-width: 18px;
`;

const Select = styled.select`
  flex: 1;
  min-width: 0;
  padding: 6px 8px;
  border-radius: ${({ theme }) => theme.radii.sm};
  border: 1px solid ${({ theme }) => theme.colors.border};
  background: ${({ theme }) => theme.colors.bg};
  color: ${({ theme }) => theme.colors.text};
`;

const Details = styled.div`
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  padding-left: 40px;
`;

const Chain = styled.label`
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 12px;
  cursor: pointer;
`;

export interface StepDraft {
  uid: string;
  agent_id: string;
  chain_previous: boolean;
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

export function StepEditor({ step, index, agents, onChange, onRemove, onOpenAgent, disabled = false }: Props) {
  const { attributes, listeners, setNodeRef, transform, transition } = useSortable({ id: step.uid, disabled });
  const agent = agents.find((a) => a.id === step.agent_id);
  const label = agent?.name ?? 'agente';

  return (
    <Item ref={setNodeRef} style={{ transform: CSS.Transform.toString(transform), transition }}>
      <Head>
        <Handle {...attributes} {...listeners} aria-label={`Reordenar ${label}`}>
          <GripVertical size={14} />
        </Handle>
        <Order>{index + 1}.</Order>
        <Select
          aria-label={`Agente do passo ${index + 1}`}
          disabled={disabled}
          value={agent ? step.agent_id : ''}
          onChange={(e) => onChange({ ...step, agent_id: e.target.value })}
        >
          {!agent && (
            <option value="" disabled>
              Agente removido — escolha outro
            </option>
          )}
          {agents.map((a) => (
            <option key={a.id} value={a.id}>
              {a.name}
            </option>
          ))}
        </Select>
        <Button $variant="ghost" type="button" onClick={onOpenAgent} aria-label={`Abrir ${label}`} title="Abrir em Propriedades → Agentes">
          <ExternalLink size={14} />
        </Button>
        <Button $variant="ghost" type="button" onClick={onRemove} disabled={disabled} aria-label={`Remover ${label}`}>
          <Trash2 size={14} />
        </Button>
      </Head>
      <Details>
        {agent && (
          <Muted>
            {modelLabel(agent.model)}
            {agent.skills.length > 0 && ` · ${agent.skills.join(', ')}`}
          </Muted>
        )}
        {agent?.can_write && <CanWriteBadge />}
        {index > 0 && (
          <Chain title="O agente recebe a resposta final do passo anterior como entrada">
            <input
              type="checkbox"
              aria-label={`Usar resposta do passo anterior no passo ${index + 1}`}
              checked={step.chain_previous}
              disabled={disabled}
              onChange={(e) => onChange({ ...step, chain_previous: e.target.checked })}
            />
            <Link2 size={12} /> Usar resposta do passo anterior
          </Chain>
        )}
      </Details>
    </Item>
  );
}

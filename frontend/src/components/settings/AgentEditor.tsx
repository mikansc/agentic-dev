import { useSortable } from '@dnd-kit/sortable';
import { CSS } from '@dnd-kit/utilities';
import { ChevronDown, ChevronRight, GripVertical, Trash2 } from 'lucide-react';
import { useState } from 'react';
import styled from 'styled-components';
import { Button, Input, Label, TextArea } from '../../styles/ui';
import type { AgentSpec } from '../../types/api';

const Item = styled.li`
  list-style: none;
  border: 1px solid ${({ theme }) => theme.colors.border};
  border-radius: ${({ theme }) => theme.radii.sm};
  background: ${({ theme }) => theme.colors.surfaceRaised};
`;

const Head = styled.div`
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 6px 8px;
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

const Fields = styled.div`
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 8px;
  padding: 0 8px 8px;
  > .wide { grid-column: 1 / -1; }
`;

interface Props {
  uid: string;
  index: number;
  agent: AgentSpec;
  onChange: (agent: AgentSpec) => void;
  onRemove: () => void;
}

export function AgentEditor({ uid, index, agent, onChange, onRemove }: Props) {
  const { attributes, listeners, setNodeRef, transform, transition } = useSortable({ id: uid });
  const [open, setOpen] = useState(!agent.name);
  const set = <K extends keyof AgentSpec>(key: K, value: AgentSpec[K]) => onChange({ ...agent, [key]: value });

  return (
    <Item ref={setNodeRef} style={{ transform: CSS.Transform.toString(transform), transition }}>
      <Head>
        <Handle {...attributes} {...listeners} aria-label={`Reordenar ${agent.name || 'agente'}`}>
          <GripVertical size={14} />
        </Handle>
        <Order>{index + 1}.</Order>
        <Button $variant="ghost" type="button" onClick={() => setOpen(!open)} style={{ flex: 1, justifyContent: 'flex-start' }}>
          {open ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
          {agent.name || 'Novo agente'}
          {agent.skills.length > 0 && <small style={{ opacity: 0.6 }}> · {agent.skills.join(', ')}</small>}
        </Button>
        <Button $variant="ghost" type="button" onClick={onRemove} aria-label={`Remover ${agent.name || 'agente'}`}>
          <Trash2 size={14} />
        </Button>
      </Head>
      {open && (
        <Fields>
          <Label>
            Nome
            <Input value={agent.name} onChange={(e) => set('name', e.target.value)} />
          </Label>
          <Label>
            Modelo
            <Input value={agent.model ?? ''} onChange={(e) => set('model', e.target.value || null)} placeholder="claude-sonnet-5-5" />
          </Label>
          <Label className="wide">
            Prompt
            <TextArea rows={4} value={agent.prompt} onChange={(e) => set('prompt', e.target.value)} />
          </Label>
          <Label>
            Skills (separadas por vírgula)
            <Input
              value={agent.skills.join(', ')}
              onChange={(e) =>
                set(
                  'skills',
                  e.target.value.split(',').map((s) => s.trim()).filter(Boolean),
                )
              }
              placeholder="git, bash, pytest"
            />
          </Label>
          <Label>
            Comando (opcional, substitui o agente LLM)
            <Input value={agent.command ?? ''} onChange={(e) => set('command', e.target.value || null)} placeholder="make test" />
          </Label>
        </Fields>
      )}
    </Item>
  );
}

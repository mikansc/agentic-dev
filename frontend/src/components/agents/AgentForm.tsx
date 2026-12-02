import { useMutation, useQueryClient } from '@tanstack/react-query';
import { ChevronDown, ChevronRight, Save } from 'lucide-react';
import { useState, type FormEvent } from 'react';
import styled from 'styled-components';
import { useHarnesses, useModels } from '../../hooks/useModels';
import { queryKeys } from '../../hooks/useWebSocket';
import { api, errorMessage } from '../../services/api';
import { Button, ErrorText, Input, Label, Muted, Row, TextArea } from '../../styles/ui';
import { modelLabel, type Agent, type AgentInput } from '../../types/api';
import { Modal } from '../layout/Modal';
import { isCliHarness } from '../settings/modelRules';
import { ToolUseWarning } from '../settings/ToolUseWarning';
import { duplicateName } from './agentDuplicate';

const Fields = styled.form`
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: ${({ theme }) => theme.space(3)};
  > .wide { grid-column: 1 / -1; }
  @media (max-width: 640px) { grid-template-columns: 1fr; }
`;

const WriteToggle = styled.label<{ $on: boolean }>`
  display: flex;
  align-items: flex-start;
  gap: 8px;
  padding: ${({ theme }) => theme.space(3)};
  border-radius: ${({ theme }) => theme.radii.sm};
  border: 1px solid ${({ $on, theme }) => ($on ? theme.colors.warning : theme.colors.border)};
  cursor: pointer;
  font-size: 13px;
  input { margin-top: 2px; }
`;

const empty: AgentInput = {
  name: '',
  description: '',
  model_id: null,
  prompt: '',
  skills: [],
  command: null,
  can_write: false,
};

function toInput(agent: Agent | null, duplicate: boolean): AgentInput {
  if (!agent) return empty;
  const { name, description, model_id, prompt, skills, command, can_write } = agent;
  return { name: duplicate ? duplicateName(name) : name, description, model_id, prompt, skills, command, can_write };
}

interface Props {
  projectId: string;
  agent: Agent | null; // null creates a new agent
  /** Prefills every field from `agent` but saves a new one; the name gets the " - duplicado" suffix. */
  duplicate?: boolean;
  onClose: () => void;
}

export function AgentForm({ projectId, agent, duplicate = false, onClose }: Props) {
  const queryClient = useQueryClient();
  const [form, setForm] = useState<AgentInput>(() => toInput(agent, duplicate));
  const [skillsText, setSkillsText] = useState(form.skills.join(', '));
  const [advanced, setAdvanced] = useState(Boolean(agent?.command));
  const set = <K extends keyof AgentInput>(key: K, value: AgentInput[K]) => setForm((f) => ({ ...f, [key]: value }));
  const harnesses = useHarnesses().data;
  const catalog = (useModels().data ?? []).filter((m) => isCliHarness(m.harness, harnesses));
  // The agent's model stays an option while the catalog loads or if it fails, so saving never changes it by accident.
  const current = agent?.model;
  const models = current && !catalog.some((m) => m.id === current.id) ? [current, ...catalog] : catalog;

  const save = useMutation({
    mutationFn: (body: AgentInput) =>
      agent && !duplicate ? api.updateAgent(projectId, agent.id, body) : api.createAgent(projectId, body),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.agents(projectId) });
      void queryClient.invalidateQueries({ queryKey: queryKeys.pipeline(projectId) });
      onClose();
    },
  });

  const submit = (e: FormEvent) => {
    e.preventDefault();
    const skills = skillsText.split(',').map((s) => s.trim()).filter(Boolean);
    save.mutate({ ...form, skills, name: form.name.trim() });
  };
  const invalid = !form.name.trim() || !form.prompt.trim();
  const title = agent ? `${duplicate ? 'Duplicar' : 'Editar'} agente — ${agent.name}` : 'Novo agente';

  return (
    <Modal title={title} onClose={onClose}>
      <Fields onSubmit={submit} aria-label="Formulário de agente">
        <Label>
          Nome
          <Input value={form.name} onChange={(e) => set('name', e.target.value)} required maxLength={200} />
        </Label>
        <Label>
          Modelo
          <Input as="select" value={form.model_id ?? ''} onChange={(e) => set('model_id', e.target.value || null)}>
            <option value="">{modelLabel(null)}</option>
            {models.map((model) => (
              <option key={model.id} value={model.id}>
                {model.harness ? `${model.title} · ${model.harness}` : model.title}
              </option>
            ))}
          </Input>
        </Label>
        <div className="wide">
          <ToolUseWarning />
        </div>
        <Label className="wide">
          Descrição
          <Input
            value={form.description}
            onChange={(e) => set('description', e.target.value)}
            placeholder="O que este agente faz"
          />
        </Label>
        <Label className="wide">
          Prompt
          <TextArea rows={8} value={form.prompt} onChange={(e) => set('prompt', e.target.value)} required />
        </Label>
        <Label className="wide">
          Skills (separadas por vírgula)
          <Input value={skillsText} onChange={(e) => setSkillsText(e.target.value)} placeholder="review, git, pytest" />
        </Label>
        <WriteToggle className="wide" $on={form.can_write}>
          <input
            type="checkbox"
            aria-label="Pode gravar no repositório"
            checked={form.can_write}
            onChange={(e) => set('can_write', e.target.checked)}
          />
          <span>
            <strong>Pode gravar no repositório</strong>
            <br />
            <Muted>
              Desligado: o agente só lê o código e devolve a resposta ao app; qualquer arquivo que ele criar ou alterar
              é desfeito ao final. Ligue apenas para agentes que implementam código (ex.: coluna Doing).
            </Muted>
          </span>
        </WriteToggle>
        <div className="wide">
          <Button $variant="ghost" type="button" onClick={() => setAdvanced(!advanced)}>
            {advanced ? <ChevronDown size={14} /> : <ChevronRight size={14} />} Avançado
          </Button>
          {advanced && (
            <Label style={{ marginTop: 8 }}>
              Comando (opcional, substitui o agente LLM)
              <Input
                value={form.command ?? ''}
                onChange={(e) => set('command', e.target.value || null)}
                placeholder="make test"
              />
            </Label>
          )}
        </div>
        {save.error && (
          <ErrorText className="wide" role="alert">
            {errorMessage(save.error)}
          </ErrorText>
        )}
        <Row className="wide" $justify="flex-end">
          <Button type="button" onClick={onClose}>
            Cancelar
          </Button>
          <Button $variant="primary" type="submit" disabled={invalid || save.isPending}>
            <Save size={14} /> Salvar agente
          </Button>
        </Row>
      </Fields>
    </Modal>
  );
}

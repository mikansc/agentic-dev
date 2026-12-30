import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ChevronDown, ChevronRight, Save } from 'lucide-react';
import { useId, useRef, useState, type FormEvent } from 'react';
import { useBlocker } from 'react-router';
import styled from 'styled-components';
import { useHarnesses, useModels } from '../../hooks/useModels';
import { queryKeys } from '../../hooks/useWebSocket';
import { api, manifestErrorMessage } from '../../services/api';
import { modelLabel, type Agent, type AgentInput, type ContextManifest } from '../../types/api';
import {
  Button,
  ChoiceCard,
  ConfirmDialog,
  ErrorText,
  Fieldset,
  FormGrid,
  Input,
  InsetCard,
  Label,
  Markdown,
  Modal,
  Muted,
  Notice,
  Row,
  Select,
  Stack,
  Tabs,
  TextArea,
} from '../ui';
import { effortLabel, isCliHarness } from '../settings/modelRules';
import { ToolUseWarning } from '../settings/ToolUseWarning';
import { AgentActionsField } from './AgentActionsField';
import { AgentContextManifestField } from './AgentContextManifestField';
import { AgentNotices } from './AgentNotices';
import { AgentTagPicker } from './AgentTagPicker';
import { RolloutNote } from './RolloutNote';
import { defaultManifest, manifestErrors } from './contextManifest';
import { agentFormSnapshot, parseSkills } from './agentFormSnapshot';
import { duplicateEffort, duplicateFallback, duplicateName, duplicateSelection } from './agentDuplicate';

const CommandLabel = styled(Label)`
  margin-top: ${({ theme }) => theme.space(2)};
`;

const empty: AgentInput = {
  name: '',
  description: '',
  model_id: null,
  prompt: '',
  skills: [],
  actions: [],
  declined_actions: [],
  command: null,
  can_write: false,
  effort: null,
  fallback_model_id: null,
  fallback_effort: null,
  is_global: false,
  tag_ids: [],
};

function toInput(agent: Agent | null, duplicate: boolean): AgentInput {
  if (!agent) return empty;
  const { name, description, model_id, prompt, command, can_write, effort } = agent;
  // A custom command replaces the LLM, so it never carries a fallback (backend `_normalize_command`).
  const fallback = command?.trim()
    ? { fallback_model_id: null, fallback_effort: null }
    : duplicate
      ? duplicateFallback(agent.fallback_model_id, agent.fallback_effort, agent.fallback_model?.available_efforts)
      : { fallback_model_id: agent.fallback_model_id, fallback_effort: agent.fallback_effort };
  return {
    name: duplicate ? duplicateName(name) : name,
    description,
    model_id,
    prompt,
    command,
    can_write,
    effort: duplicate ? duplicateEffort(effort, agent.model?.available_efforts) : effort,
    ...fallback,
    // Actions, skills and scope of a copy follow the original; a copy of a global agent is born global (D13).
    ...duplicateSelection(agent),
  };
}

function initialManifest(agent: Agent | null): ContextManifest {
  return agent?.context_manifest ?? defaultManifest();
}

function baselineSnapshot(agent: Agent | null, duplicate: boolean): string {
  const input = toInput(agent, duplicate);
  return agentFormSnapshot(input, input.skills.join(', '), initialManifest(agent));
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
  // A legacy agent (null manifest) shows the RF-02 default; it is sent only once the section is edited (D18).
  const [manifest, setManifest] = useState<ContextManifest>(() => initialManifest(agent));
  const [manifestEdited, setManifestEdited] = useState(false);
  // The baseline follows the agent's identity and version; a new version resets the form to it (D10).
  const baselineKey = agent ? `${agent.id}:${agent.version}:${duplicate}` : 'new';
  const [applied, setApplied] = useState(() => ({
    key: baselineKey,
    snapshot: baselineSnapshot(agent, duplicate),
  }));
  if (applied.key !== baselineKey) {
    const next = toInput(agent, duplicate);
    setApplied({ key: baselineKey, snapshot: baselineSnapshot(agent, duplicate) });
    setForm(next);
    setSkillsText(next.skills.join(', '));
    setManifest(initialManifest(agent));
    setManifestEdited(false);
  }
  const [advanced, setAdvanced] = useState(Boolean(agent?.command));
  const set = <K extends keyof AgentInput>(key: K, value: AgentInput[K]) => setForm((f) => ({ ...f, [key]: value }));
  const harnesses = useHarnesses().data;
  const catalog = (useModels().data ?? []).filter((m) => isCliHarness(m.harness, harnesses));
  // The agent's model stays an option while the catalog loads or if it fails, so saving never changes it by accident.
  const current = agent?.model;
  const models = current && !catalog.some((m) => m.id === current.id) ? [current, ...catalog] : catalog;
  const selectedModel = models.find((m) => m.id === form.model_id);
  const levels = selectedModel?.available_efforts ?? [];
  // A saved effort the model no longer lists stays selectable, so saving does not silently clear it (D12).
  const orphanEffort = selectedModel && form.effort !== null && !levels.includes(form.effort) ? form.effort : null;
  const showEffort = selectedModel !== undefined && (levels.length > 0 || orphanEffort !== null);
  const changeModel = (modelId: string | null) => {
    setForm((currentForm) => {
      const nextModel = models.find((m) => m.id === modelId);
      const keep = currentForm.effort !== null && (nextModel?.available_efforts ?? []).includes(currentForm.effort);
      return { ...currentForm, model_id: modelId, effort: keep ? currentForm.effort : null };
    });
  };

  // A custom command replaces the LLM, so the fallback is hidden and saved empty (backend `_normalize_command`).
  const hasCommand = Boolean(form.command?.trim());
  // Same resilience as the main model: the saved fallback stays an option if the catalog fails or drops it (D7).
  const currentFallback = agent?.fallback_model;
  const fallbackModels =
    currentFallback && !catalog.some((m) => m.id === currentFallback.id) ? [currentFallback, ...catalog] : catalog;
  const selectedFallback = fallbackModels.find((m) => m.id === form.fallback_model_id);
  const fallbackLevels = selectedFallback?.available_efforts ?? [];
  const orphanFallbackEffort =
    selectedFallback && form.fallback_effort !== null && !fallbackLevels.includes(form.fallback_effort)
      ? form.fallback_effort
      : null;
  const showFallbackEffort =
    !hasCommand && selectedFallback !== undefined && (fallbackLevels.length > 0 || orphanFallbackEffort !== null);
  // Shown instead of silently clearing the fallback, so the user decides which of the two to change.
  const sameAsPrimary = !hasCommand && form.model_id !== null && form.model_id === form.fallback_model_id;
  const fallbackHelpId = useId();
  const fallbackErrorId = useId();
  const changeFallback = (modelId: string | null) => {
    setForm((currentForm) => {
      const nextModel = fallbackModels.find((m) => m.id === modelId);
      const effort = currentForm.fallback_effort;
      const keep = effort !== null && (nextModel?.available_efforts ?? []).includes(effort);
      return { ...currentForm, fallback_model_id: modelId, fallback_effort: keep ? effort : null };
    });
  };
  const changeCommand = (command: string | null) => {
    setForm((currentForm) =>
      command?.trim()
        ? { ...currentForm, command, fallback_model_id: null, fallback_effort: null }
        : { ...currentForm, command },
    );
  };

  // Only the detail carries the skills not found; a copy is a new version, so the warning does not apply to it.
  const editing = Boolean(agent && !duplicate);
  const detail = useQuery({
    queryKey: queryKeys.agent(projectId, agent?.id ?? ''),
    queryFn: () => api.getAgent(projectId, agent?.id ?? ''),
    enabled: editing,
  });

  const isAlreadyGlobal = Boolean(agent && !duplicate && agent.is_global);
  const isPromoting = Boolean(agent && !duplicate && !agent.is_global && form.is_global);

  // Dirty = the normalized current state differs from the one derived from the agent as loaded.
  const isDirty =
    agentFormSnapshot(form, skillsText, manifestEdited ? manifest : initialManifest(agent)) !== applied.snapshot;
  // Refs let the blocker (a stable function) read the latest state without re-subscribing (D12).
  const guard = useRef({ dirty: false, saving: false, skip: false });
  const [discardAsked, setDiscardAsked] = useState(false);

  const save = useMutation({
    mutationFn: (body: Partial<AgentInput>) =>
      agent && !duplicate ? api.updateAgent(projectId, agent.id, body) : api.createAgent(projectId, body as AgentInput),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.agents(projectId) });
      void queryClient.invalidateQueries({ queryKey: queryKeys.pipeline(projectId) });
      // A successful save closes straight away: the blocker and requestClose both skip the prompt (D5).
      guard.current.skip = true;
      onClose();
    },
  });
  guard.current.dirty = isDirty;
  guard.current.saving = save.isPending;

  // Only editing is bound to the URL, so only it can be left by Voltar, a link or another ?agent= (D11).
  const blocker = useBlocker(() => editing && guard.current.dirty && !guard.current.saving && !guard.current.skip);
  const blocked = blocker.state === 'blocked';

  /** Single exit for Esc, backdrop, X and Cancelar: asks first when there are unsaved edits. */
  const requestClose = () => {
    if (guard.current.dirty && !guard.current.saving && !guard.current.skip) setDiscardAsked(true);
    else onClose();
  };
  const confirmDiscard = () => {
    guard.current.skip = true;
    setDiscardAsked(false);
    if (blocked) blocker.proceed();
    else onClose();
  };
  const cancelDiscard = () => {
    setDiscardAsked(false);
    if (blocked) blocker.reset();
  };

  const manifestProblems = manifestErrors(manifest);
  const invalid = !form.name.trim() || !form.prompt.trim() || sameAsPrimary || manifestProblems.length > 0;
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (invalid) return;
    const skills = parseSkills(skillsText);
    // Without a model the API rejects an effort, so the field also saves empty (D12).
    const payload: Partial<AgentInput> = {
      ...form,
      skills,
      name: form.name.trim(),
      effort: selectedModel ? form.effort : null,
      fallback_model_id: hasCommand ? null : form.fallback_model_id,
      fallback_effort: !hasCommand && selectedFallback ? form.fallback_effort : null,
    };
    if (isAlreadyGlobal) {
      delete payload.is_global;
    }
    if (!agent || duplicate || manifestEdited) payload.context_manifest = manifest;
    save.mutate(payload);
  };
  const title = agent ? `${duplicate ? 'Duplicar' : 'Editar'} agente — ${agent.name}` : 'Novo agente';

  return (
    <>
    <Modal title={title} onClose={requestClose}>
      <form onSubmit={submit} aria-label="Formulário de agente">
        <Stack $gap={3}>
          <FormGrid>
            <Label>
              Nome
              <Input value={form.name} onChange={(e) => set('name', e.target.value)} required maxLength={200} />
            </Label>
            <Label>
              Modelo
              <Select $fullWidth value={form.model_id ?? ''} onChange={(e) => changeModel(e.target.value || null)}>
                <option value="">{modelLabel(null)}</option>
                {models.map((model) => (
                  <option key={model.id} value={model.id}>
                    {model.harness ? `${model.title} · ${model.harness}` : model.title}
                  </option>
                ))}
              </Select>
            </Label>
          </FormGrid>
          {showEffort && (
            <Label>
              Esforço
              <Select
                $fullWidth
                value={form.effort ?? ''}
                onChange={(e) => set('effort', (e.target.value || null) as AgentInput['effort'])}
              >
                <option value="">Nenhum (padrão da CLI)</option>
                {orphanEffort !== null && <option value={orphanEffort}>{effortLabel(orphanEffort)}</option>}
                {levels.map((level) => (
                  <option key={level} value={level}>
                    {effortLabel(level)}
                  </option>
                ))}
              </Select>
            </Label>
          )}
          {!hasCommand && (
            <Stack $gap={1}>
              <Label>
                Modelo de fallback
                <Select
                  $fullWidth
                  value={form.fallback_model_id ?? ''}
                  onChange={(e) => changeFallback(e.target.value || null)}
                  aria-describedby={sameAsPrimary ? `${fallbackHelpId} ${fallbackErrorId}` : fallbackHelpId}
                  aria-invalid={sameAsPrimary || undefined}
                >
                  <option value="">Nenhum</option>
                  {fallbackModels.map((model) => (
                    <option key={model.id} value={model.id} disabled={model.id === form.model_id}>
                      {model.harness ? `${model.title} · ${model.harness}` : model.title}
                    </option>
                  ))}
                </Select>
              </Label>
              <Muted id={fallbackHelpId}>
                Opcional. Atua em cards do Kanban, Discover, refinamento técnico e geração de cards: em caso de falha
                elegível do modelo principal, o conteúdo da etapa será enviado ao modelo de fallback configurado, que
                pode pertencer a outro provedor. Não se aplica a etapas sem inteligência artificial.
              </Muted>
              {sameAsPrimary && (
                <ErrorText id={fallbackErrorId}>
                  O modelo de fallback deve ser diferente do modelo principal. Escolha outro fallback ou outro modelo.
                </ErrorText>
              )}
            </Stack>
          )}
          {showFallbackEffort && (
            <Label>
              Esforço do fallback
              <Select
                $fullWidth
                value={form.fallback_effort ?? ''}
                onChange={(e) => set('fallback_effort', (e.target.value || null) as AgentInput['fallback_effort'])}
              >
                <option value="">Nenhum (padrão da CLI)</option>
                {orphanFallbackEffort !== null && <option value={orphanFallbackEffort}>{effortLabel(orphanFallbackEffort)}</option>}
                {fallbackLevels.map((level) => (
                  <option key={level} value={level}>
                    {effortLabel(level)}
                  </option>
                ))}
              </Select>
            </Label>
          )}
          <ToolUseWarning />
          <AgentNotices
            agentName={form.name.trim() || 'sem nome'}
            model={selectedModel}
            fallbackModel={selectedFallback}
            command={form.command}
            skillsNotFound={editing ? detail.data?.skills_not_found : undefined}
            manifestWarnings={editing ? detail.data?.warnings : undefined}
          />
          <Label>
            Descrição
            <Input
              value={form.description}
              onChange={(e) => set('description', e.target.value)}
              placeholder="O que este agente faz"
            />
          </Label>
          <Fieldset>
            <legend>Prompt</legend>
            <Tabs
              label="Modo do prompt"
              panelId="agent-prompt-panel"
              tabs={[
                {
                  id: 'prompt',
                  label: 'Prompt',
                  content: (
                    <TextArea
                      aria-label="Prompt"
                      rows={8}
                      value={form.prompt}
                      onChange={(e) => set('prompt', e.target.value)}
                      required
                    />
                  ),
                },
                {
                  id: 'preview',
                  label: 'Preview',
                  content: (
                    <InsetCard data-testid="agent-prompt-preview" $minHeight={180}>
                      {form.prompt.trim() ? (
                        <Markdown>{form.prompt}</Markdown>
                      ) : (
                        <Muted>Nenhum prompt informado.</Muted>
                      )}
                    </InsetCard>
                  ),
                },
              ]}
            />
          </Fieldset>
          <Label>
            Skills (separadas por vírgula)
            <Input value={skillsText} onChange={(e) => setSkillsText(e.target.value)} placeholder="review, git, pytest" />
          </Label>
          <Stack $gap={1}>
            <AgentTagPicker value={form.tag_ids} onChange={(tagIds) => set('tag_ids', tagIds)} knownTags={agent?.tags} />
            <Muted>
              Tags são puramente organizacionais: não restringem a execução do agente nem alteram a versão dele.
              Uma tag nova é salva no catálogo na hora, mas só é vinculada ao agente ao salvar o agente.
            </Muted>
          </Stack>
          {agent && !duplicate && <RolloutNote agent={agent} />}
          <AgentContextManifestField
            manifest={manifest}
            errors={manifestProblems}
            onChange={(next) => {
              setManifest(next);
              setManifestEdited(true);
            }}
          />
          <AgentActionsField
            actions={form.actions}
            declinedActions={form.declined_actions}
            manifest={manifest}
            onDeclinedChange={(declined) => set('declined_actions', declined)}
            onChange={(actions) => set('actions', actions)}
            savedActions={editing ? agent?.actions : undefined}
            isGlobal={isAlreadyGlobal}
            usages={detail.data?.usages}
          />
          <ChoiceCard
            as="label"
            $selected={form.can_write}
            $tone={form.can_write ? 'warning' : 'default'}
          >
            <span>
              <input
                type="checkbox"
                aria-label="Pode gravar no repositório"
                checked={form.can_write}
                onChange={(e) => set('can_write', e.target.checked)}
              />{' '}
              <strong>Pode gravar no repositório</strong>
            </span>
            <Muted>
              Desligado: o agente só lê o código e devolve a resposta ao app; qualquer arquivo que ele criar ou alterar
              é desfeito ao final. Ligue apenas para agentes que implementam código (ex.: coluna Doing).
            </Muted>
          </ChoiceCard>
          <ChoiceCard
            as="label"
            $selected={Boolean(form.is_global)}
            $tone={form.is_global ? 'info' : 'default'}
            $disabled={isAlreadyGlobal}
          >
            <span>
              <input
                type="checkbox"
                aria-label="Agente global"
                checked={Boolean(form.is_global)}
                disabled={isAlreadyGlobal}
                onChange={(e) => set('is_global', e.target.checked)}
              />{' '}
              <strong>Agente global</strong>
            </span>
            <Muted>
              {isAlreadyGlobal
                ? 'Este agente é global e está disponível em todos os projetos. Não é possível convertê-lo de volta para local.'
                : 'Disponível para reutilização em todos os projetos.'}
            </Muted>
          </ChoiceCard>
          {isPromoting && (
            <Notice $tone="warning" role="status">
              A promoção para agente global é irreversível: depois de salvo, o agente não poderá voltar a ser local
              deste projeto.
            </Notice>
          )}
          <div>
            <Button $variant="ghost" type="button" onClick={() => setAdvanced(!advanced)}>
              {advanced ? <ChevronDown size={14} /> : <ChevronRight size={14} />} Avançado
            </Button>
            {advanced && (
              <CommandLabel>
                Comando (opcional, substitui o agente LLM)
                <Input
                  value={form.command ?? ''}
                  onChange={(e) => changeCommand(e.target.value || null)}
                  placeholder="make test"
                />
              </CommandLabel>
            )}
          </div>
          {save.error && <ErrorText role="alert">{manifestErrorMessage(save.error)}</ErrorText>}
          <Row $justify="flex-end">
            <Button type="button" onClick={requestClose}>
              Cancelar
            </Button>
            <Button $variant="primary" type="submit" disabled={invalid || save.isPending}>
              <Save size={14} /> Salvar agente
            </Button>
          </Row>
        </Stack>
      </form>
    </Modal>
      {(discardAsked || blocked) && (
        <ConfirmDialog
          title="Descartar alterações?"
          message="Você tem alterações não salvas neste agente. Se sair agora, elas serão perdidas."
          confirmLabel="Descartar alterações"
          danger
          onConfirm={confirmDiscard}
          onCancel={cancelDiscard}
        />
      )}
    </>
  );
}

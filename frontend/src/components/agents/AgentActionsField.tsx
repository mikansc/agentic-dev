import { Fragment, useState } from 'react';
import { useAgentActions } from '../../hooks/useModels';
import type { AgentActionGroup, AgentActionsCatalog, AgentUsage, ContextManifest } from '../../types/api';
import { Badge, ConfirmDialog, Disclosure, Fieldset, InlineCode, Muted, MultiSelectMenu, Notice, PlainList, Stack, type MultiSelectOption, type MultiSelectToggleControls } from '../ui';
import { AgentGroupActionsModal } from './AgentGroupActionsModal';
import {
  excludedSections,
  sameActionSets,
  groupActiveConflicts,
  groupState,
  newActions,
  removedActions,
  toggleGroup,
  unknownActions,
} from './agentActionGroups';

const SECTION_LABEL = { card: 'o card', epic: 'o épico', scope: 'o escopo', handoff: 'o handoff' } as const;

interface Props {
  /** Operations the agent has selected; the field edits them a whole group at a time (epic 1cc2aba3, D3, D4). */
  actions: string[];
  /** Operations of a partial group switched off on purpose; they are not "new" (epic 94ba4cc2, D1). */
  declinedActions: string[];
  /** The manifest being edited: operations that read a section it excludes show a conflict (D4). */
  manifest: ContextManifest;
  /** Called with the new declined list when the group's editor window changes it (epic 94ba4cc2, D8). */
  onDeclinedChange: (declined: string[]) => void;
  onChange: (actions: string[]) => void;
  /** Operations the agent had saved; present only when editing, so a new agent or a copy never warns (D10). */
  savedActions?: string[];
  /** The saved agent is global: a removal reaches every project. */
  isGlobal?: boolean;
  /** Pipeline usages of the agent; undefined while the detail loads or when it fails, then only `isGlobal` counts. */
  usages?: AgentUsage[];
}

export const REMOVAL_IN_USE_NOTICE =
  'Remover ações afeta a próxima execução dos cards que usam este agente. Nada é bloqueado e você pode salvar normalmente.';
export const REMOVAL_GLOBAL_NOTICE =
  'Este agente é global: remover ações afeta a próxima execução em todos os projetos. Nada é bloqueado e você pode salvar normalmente.';

function BlockedActions({ catalog }: { catalog: AgentActionsCatalog }) {
  const reasonLabel = (id: string) => catalog.reasons.find((reason) => reason.id === id)?.label ?? id;
  return (
    <Disclosure $variant="panel" $size="md" summary={`Sempre bloqueadas (${catalog.blocked.length})`}>
      <Stack $gap={1}>
        <Muted>Nenhum agente pode usar estas ações, mesmo com o grupo marcado.</Muted>
        <PlainList $gap={1} aria-label="Ações sempre bloqueadas">
          {catalog.blocked.map((item) => (
            <li key={item.name}>
              <InlineCode>{item.name}</InlineCode> <Muted>— {reasonLabel(item.reason)}</Muted>
            </li>
          ))}
        </PlainList>
      </Stack>
    </Disclosure>
  );
}

/** Marks the MCP operations the agent can use, by group, and lists the always-blocked ones with their reason. */
export function AgentActionsField({ actions, declinedActions, manifest, onDeclinedChange, onChange, savedActions, isGlobal = false, usages }: Props) {
  const { data: catalog, isError } = useAgentActions();
  const [completing, setCompleting] = useState<AgentActionGroup | null>(null);
  const [editing, setEditing] = useState<AgentActionGroup | null>(null);
  const unknown = catalog ? unknownActions(catalog, actions) : [];
  const excluded = excludedSections(manifest);
  const removed = savedActions ? removedActions(savedActions, actions) : [];
  const reach = removed.length > 0 ? (isGlobal ? REMOVAL_GLOBAL_NOTICE : usages && usages.length > 0 ? REMOVAL_IN_USE_NOTICE : null) : null;
  const options: MultiSelectOption[] = (catalog?.groups ?? []).map((group) => {
    const added = newActions(group, actions, declinedActions);
    const state = groupState(group, actions);
    const held = group.actions.filter((name) => actions.includes(name)).length;
    const conflicts = catalog ? groupActiveConflicts(group, actions, catalog.reads, excluded) : [];
    const conflictText = conflicts
      .map((conflict) => `${conflict.action} lê ${conflict.sections.map((section) => SECTION_LABEL[section]).join(' e ')}`)
      .join('; ');
    return {
      value: group.id,
      label: group.label,
      partial: state === 'partial',
      summaryLabel: state === 'partial' ? `${group.label} · ${held}/${group.actions.length}` : undefined,
      trailing: (
        <>
          {conflicts.length > 0 && (
            <Badge $tone="warning" title={conflictText}>
              Conflito: {conflictText}
            </Badge>
          )}
          <span>
            {held}/{group.actions.length}
          </span>
        </>
      ),
      secondaryAction: { label: 'Editar ações', onSelect: () => setEditing(group) },
      description: group.actions.map((name, index) => (
        <Fragment key={name}>
          {index > 0 && ', '}
          {name}
          {added.includes(name) && (
            <>
              {' '}
              <Badge $tone="info">Nova · desligada</Badge>
            </>
          )}
        </Fragment>
      )),
    };
  });
  const selectedGroups = (catalog?.groups ?? []).filter((group) => groupState(group, actions) !== 'none').map((group) => group.id);
  /** Off turns the whole group on, whole turns it off; a partial group asks first, since it re-enables operations (D6). */
  const onToggle = (groupId: string, { close }: MultiSelectToggleControls) => {
    const toggled = (catalog?.groups ?? []).find((group) => group.id === groupId);
    if (!toggled || !catalog) return;
    const state = groupState(toggled, actions);
    if (state === 'partial') {
      close();
      setCompleting(toggled);
      return;
    }
    onChange(toggleGroup(toggled, actions, state === 'none', catalog));
  };
  const missing = completing ? completing.actions.filter((name) => !actions.includes(name)).length : 0;
  return (
    <Fieldset>
      <legend>Ações do agente</legend>
      <Muted>Operações do servidor MCP que o agente pode usar. Escolha um grupo para liberar todas as ações dele.</Muted>
      {isError && (
        <Notice $tone="danger">
          Não foi possível carregar as ações disponíveis. As ações já salvas do agente serão mantidas.
        </Notice>
      )}
      {catalog && (
        <>
          <MultiSelectMenu
            ariaLabel="Ações do agente"
            placeholder="Nenhuma ação liberada"
            values={selectedGroups}
            options={options}
            onToggle={onToggle}
          />
          {unknown.length > 0 && (
            <Notice $tone="warning">
              Ações salvas que não estão mais no catálogo: {unknown.join(', ')}. Elas continuam na lista do agente e
              podem impedir o salvamento.
            </Notice>
          )}
          <BlockedActions catalog={catalog} />
          {completing && (
            <ConfirmDialog
              title={`Completar o grupo ${completing.label}?`}
              message={`${missing} ${missing === 1 ? 'ação desligada será religada' : 'ações desligadas serão religadas'}.`}
              confirmLabel="Completar grupo"
              secondaryLabel="Editar ações"
              onSecondary={() => {
                setEditing(completing);
                setCompleting(null);
              }}
              onConfirm={() => {
                onChange(toggleGroup(completing, actions, true, catalog));
                setCompleting(null);
              }}
              onCancel={() => setCompleting(null)}
            />
          )}
          {editing && (
            <AgentGroupActionsModal
              group={editing}
              catalog={catalog}
              actions={actions}
              declinedActions={declinedActions}
              manifest={manifest}
              onConfirm={(next) => {
                if (!sameActionSets(next.actions, actions)) onChange(next.actions);
                if (!sameActionSets(next.declined, declinedActions)) onDeclinedChange(next.declined);
              }}
              onClose={() => setEditing(null)}
            />
          )}
        </>
      )}
      {reach && (
        <Notice $tone="info" role="status">
          {reach}
        </Notice>
      )}
    </Fieldset>
  );
}

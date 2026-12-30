import { Fragment } from 'react';
import { useAgentActions } from '../../hooks/useModels';
import type { AgentActionsCatalog } from '../../types/api';
import { Badge, Disclosure, Fieldset, InlineCode, Muted, MultiSelectMenu, Notice, PlainList, Stack, type MultiSelectOption } from '../ui';
import { groupState, newActions, toggleGroup, unknownActions } from './agentActionGroups';

interface Props {
  /** Operations the agent has selected; the field edits them a whole group at a time (epic 1cc2aba3, D3, D4). */
  actions: string[];
  onChange: (actions: string[]) => void;
}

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
export function AgentActionsField({ actions, onChange }: Props) {
  const { data: catalog, isError } = useAgentActions();
  const unknown = catalog ? unknownActions(catalog, actions) : [];
  const options: MultiSelectOption[] = (catalog?.groups ?? []).map((group) => {
    const added = newActions(group, actions);
    return {
      value: group.id,
      label: group.label,
      partial: groupState(group, actions) === 'partial',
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
  /** The toggled group completes when partial or off and clears when whole, so the payload keeps the group semantics (D9). */
  const onSelect = (next: string[]) => {
    const toggled = (catalog?.groups ?? []).find((group) => selectedGroups.includes(group.id) !== next.includes(group.id));
    if (toggled && catalog) onChange(toggleGroup(toggled, actions, groupState(toggled, actions) !== 'all', catalog));
  };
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
            onChange={onSelect}
          />
          {unknown.length > 0 && (
            <Notice $tone="warning">
              Ações salvas que não estão mais no catálogo: {unknown.join(', ')}. Elas continuam na lista do agente e
              podem impedir o salvamento.
            </Notice>
          )}
          <BlockedActions catalog={catalog} />
        </>
      )}
    </Fieldset>
  );
}

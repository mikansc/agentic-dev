import { Fragment } from 'react';
import { useAgentActions } from '../../hooks/useModels';
import type { AgentActionsCatalog } from '../../types/api';
import { Badge, CheckboxField, Fieldset, InlineCode, Muted, Notice, PlainList, Stack, Text } from '../ui';
import { groupState, newActions, toggleGroup, unknownActions } from './agentActionGroups';

interface Props {
  /** Operations the agent has selected; the field edits them a whole group at a time (epic 1cc2aba3, D3, D4). */
  actions: string[];
  onChange: (actions: string[]) => void;
}

function BlockedActions({ catalog }: { catalog: AgentActionsCatalog }) {
  const reasonLabel = (id: string) => catalog.reasons.find((reason) => reason.id === id)?.label ?? id;
  return (
    <Stack $gap={1}>
      <Text $weight={600}>Sempre bloqueadas</Text>
      <Muted>Nenhum agente pode usar estas ações, mesmo com o grupo marcado.</Muted>
      <PlainList $gap={1} aria-label="Ações sempre bloqueadas">
        {catalog.blocked.map((item) => (
          <li key={item.name}>
            <InlineCode>{item.name}</InlineCode> <Muted>— {reasonLabel(item.reason)}</Muted>
          </li>
        ))}
      </PlainList>
    </Stack>
  );
}

/** Marks the MCP operations the agent can use, by group, and lists the always-blocked ones with their reason. */
export function AgentActionsField({ actions, onChange }: Props) {
  const { data: catalog, isError } = useAgentActions();
  const unknown = catalog ? unknownActions(catalog, actions) : [];
  return (
    <Fieldset>
      <legend>Ações do agente</legend>
      <Muted>Operações do servidor MCP que o agente pode usar. Marque um grupo para liberar todas as ações dele.</Muted>
      {isError && (
        <Notice $tone="danger">
          Não foi possível carregar as ações disponíveis. As ações já salvas do agente serão mantidas.
        </Notice>
      )}
      {catalog && (
        <>
          <Stack $gap={2}>
            {catalog.groups.map((group) => {
              const state = groupState(group, actions);
              const added = newActions(group, actions);
              return (
                <CheckboxField
                  key={group.id}
                  label={group.label}
                  checked={state === 'all'}
                  indeterminate={state === 'partial'}
                  onChange={(e) => onChange(toggleGroup(group, actions, e.target.checked))}
                  description={group.actions.map((name, index) => (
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
                  ))}
                />
              );
            })}
          </Stack>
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

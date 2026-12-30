import { useState } from 'react';
import type { AgentActionGroup, AgentActionsCatalog, ContextManifest, ReadSection } from '../../types/api';
import { Badge, Button, CheckboxField, InlineCode, Modal, Muted, Notice, Row, SearchInput, SegmentedControl, Stack } from '../ui';
import {
  READ_SECTION_LABEL,
  actionConflicts,
  applyGroupDraft,
  excludedSections,
  filterGroupActions,
  groupActiveConflicts,
  groupState,
  newActions,
  type GroupActionFilter,
} from './agentActionGroups';

interface Props {
  group: AgentActionGroup;
  catalog: AgentActionsCatalog;
  /** The agent's operations and declined operations as the form holds them now. */
  actions: string[];
  declinedActions: string[];
  /** The manifest being edited: conflicts follow it live, also while the window is open. */
  manifest: ContextManifest;
  /** Confirmed lists, only when the member changed something. */
  onConfirm: (next: { actions: string[]; declined: string[] }) => void;
  /** Discards the draft; the agent form stays open. */
  onClose: () => void;
}

const sectionList = (sections: readonly ReadSection[]) => sections.map((section) => READ_SECTION_LABEL[section].toLowerCase()).join(' e ');

/**
 * Edits one group's operations one by one on a local draft (epic 94ba4cc2, D7): search, quick filters and
 * shortcuts that act on what is shown. Nothing reaches the form until the member confirms; the "Nova · desligada"
 * mark only goes away for operations the member switched at least once (D8).
 */
export function AgentGroupActionsModal({ group, catalog, actions, declinedActions, manifest, onConfirm, onClose }: Props) {
  // What the window opened with: the new marks and the group state do not move while the member edits.
  const [opened] = useState(() => ({
    state: groupState(group, actions),
    added: newActions(group, actions, declinedActions),
  }));
  const [draft, setDraft] = useState<ReadonlySet<string>>(() => new Set(group.actions.filter((name) => actions.includes(name))));
  const [touched, setTouched] = useState<ReadonlySet<string>>(() => new Set());
  const [query, setQuery] = useState('');
  const [filter, setFilter] = useState<GroupActionFilter>('all');

  const excluded = excludedSections(manifest);
  const { reads } = catalog;
  const shown = filterGroupActions(group.actions, { query, filter, draft, added: opened.added, reads, excluded });
  const filtering = query.trim() !== '' || filter !== 'all';
  const conflicts = groupActiveConflicts(group, [...draft], reads, excluded).length;
  const readSections = [...new Set(group.actions.flatMap((name) => reads[name] ?? []))];

  const filters = [
    { value: 'all', label: 'Todas' },
    { value: 'on', label: 'Ligadas' },
    { value: 'off', label: 'Desligadas' },
    { value: 'conflict', label: 'Em conflito' },
    ...(opened.added.length > 0 ? [{ value: 'new', label: 'Novas' }] : []),
  ];

  const toggle = (name: string, on: boolean) => {
    setDraft((current) => {
      const next = new Set(current);
      if (on) next.add(name);
      else next.delete(name);
      return next;
    });
    setTouched((current) => new Set(current).add(name));
  };
  /** Acts only on the shown operations; the ones already in that state are not touched. */
  const setShown = (on: boolean) => {
    const changing = shown.filter((name) => draft.has(name) !== on);
    if (changing.length === 0) return;
    setDraft((current) => {
      const next = new Set(current);
      changing.forEach((name) => (on ? next.add(name) : next.delete(name)));
      return next;
    });
    setTouched((current) => new Set([...current, ...changing]));
  };
  const clearFilters = () => {
    setQuery('');
    setFilter('all');
  };
  const confirm = () => {
    if (touched.size > 0) {
      onConfirm(
        applyGroupDraft({ group, actions, declined: declinedActions, draft, touched, openedState: opened.state, catalog }),
      );
    }
    onClose();
  };

  const scope = filtering ? `${shown.length} ${shown.length === 1 ? 'exibida' : 'exibidas'}` : 'todas';
  return (
    <Modal title={`Editar ações · ${group.label}`} onClose={onClose} $size="md">
      <Stack $gap={3}>
        <Row $gap={3}>
          <Badge $tone="neutral">
            {draft.size}/{group.actions.length} ligadas
          </Badge>
          {conflicts > 0 && (
            <Badge $tone="danger">
              {conflicts} {conflicts === 1 ? 'conflito ativo' : 'conflitos ativos'}
            </Badge>
          )}
        </Row>
        {readSections.length > 0 && <Muted>Seções lidas pelo grupo: {readSections.map((s) => READ_SECTION_LABEL[s]).join(', ')}.</Muted>}
        {opened.added.length > 0 && (
          <Notice $tone="info">
            {opened.added.length} {opened.added.length === 1 ? 'ação nova está desligada' : 'ações novas estão desligadas'} até
            você revisar.
          </Notice>
        )}
        <SearchInput
          aria-label="Buscar ações"
          placeholder="Buscar por ação ou seção"
          autoFocus
          value={query}
          onValueChange={setQuery}
          // The window sits inside the agent form: Enter must not submit it.
          onKeyDown={(event) => {
            if (event.key === 'Enter') event.preventDefault();
          }}
        />
        <Row $gap={2}>
          <SegmentedControl aria-label="Filtrar ações" options={filters} value={filter} onChange={(value) => setFilter(value as GroupActionFilter)} />
        </Row>
        <Row $gap={2}>
          <Button type="button" $size="sm" onClick={() => setShown(true)}>
            {filtering ? `Marcar ${scope}` : 'Marcar todas'}
          </Button>
          <Button type="button" $size="sm" onClick={() => setShown(false)}>
            {filtering ? `Desmarcar ${scope}` : 'Desmarcar todas'}
          </Button>
        </Row>
        {shown.length === 0 ? (
          <Stack $gap={2}>
            <Muted>Nenhuma ação encontrada.</Muted>
            <div>
              <Button type="button" $size="sm" onClick={clearFilters}>
                Limpar busca e filtros
              </Button>
            </div>
          </Stack>
        ) : (
          <Stack $gap={2} role="group" aria-label="Ações do grupo">
            {shown.map((name) => {
              const on = draft.has(name);
              const sections = actionConflicts(name, reads, excluded);
              const own = reads[name] ?? [];
              return (
                <CheckboxField
                  key={name}
                  checked={on}
                  onChange={(event) => toggle(name, event.target.checked)}
                  label={
                    <>
                      <InlineCode>{name}</InlineCode>
                      {opened.added.includes(name) && !touched.has(name) && (
                        <>
                          {' '}
                          <Badge $tone="info">Nova · desligada</Badge>
                        </>
                      )}
                    </>
                  }
                  description={
                    sections.length > 0 ? (
                      on ? (
                        <Badge $tone="danger">
                          Lê {sectionList(sections)}, {sections.length === 1 ? 'excluída' : 'excluídas'} do contexto
                        </Badge>
                      ) : (
                        <Muted>Entrará em conflito se religada</Muted>
                      )
                    ) : own.length > 0 ? (
                      <>Lê {own.map((section) => READ_SECTION_LABEL[section]).join(', ')}</>
                    ) : undefined
                  }
                />
              );
            })}
          </Stack>
        )}
        <Row $justify="flex-end">
          <Button type="button" onClick={onClose}>
            Cancelar
          </Button>
          <Button type="button" $variant="primary" onClick={confirm}>
            Confirmar
          </Button>
        </Row>
      </Stack>
    </Modal>
  );
}

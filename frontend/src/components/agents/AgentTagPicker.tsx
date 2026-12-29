import { useQueryClient } from '@tanstack/react-query';
import { Plus } from 'lucide-react';
import { useId, useMemo, useState, type KeyboardEvent } from 'react';
import { useAgentTags, useCreateAgentTag } from '../../hooks/useAgentTags';
import { queryKeys } from '../../hooks/useWebSocket';
import { api, errorCode, errorMessage } from '../../services/api';
import type { AgentTagRef } from '../../types/api';
import { AgentTagBadge, ErrorText, Input, Label, Listbox, Muted, Row, Stack, type ListboxItem } from '../ui';

/** Same limits as the API: 40 characters per name and 20 tags per agent (`backend/app/schemas`). */
export const TAG_NAME_MAX = 40;
export const AGENT_TAGS_MAX = 20;

const CREATE_VALUE = '__create__';

/**
 * Normalized key of a tag name, mirroring the backend (`normalize_tag_name`): strip, NFD without combining
 * marks, lowercase. A divergence from the backend's casefold is covered by the 409 handling in the picker.
 */
export function normalizeTagName(value: string): string {
  return value.trim().normalize('NFD').replace(/\p{Mn}/gu, '').toLowerCase();
}

interface Props {
  /** Ids of the tags linked to the draft of the agent. */
  value: string[];
  onChange: (tagIds: string[]) => void;
  /** Tags the agent already carries: shown by name even while the catalog loads or if it fails. */
  knownTags?: readonly AgentTagRef[];
}

/**
 * Keyboard-accessible tag selector of the agent form (epic b88e5fc2, D7): type to search the catalog, pick or
 * remove tags, or quickly create one (automatic color). The catalog write happens at once, but the link to the
 * agent only goes out when the form is saved. An equivalent name reuses the existing tag, even when another
 * client wins the race (409 `tag_name_conflict`).
 */
export function AgentTagPicker({ value, onChange, knownTags = [] }: Props) {
  const queryClient = useQueryClient();
  const catalog = useAgentTags().data;
  const create = useCreateAgentTag();
  const [query, setQuery] = useState('');
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const [created, setCreated] = useState<AgentTagRef[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const listId = useId();
  const optionId = (index: number) => `${listId}-option-${index}`;

  const byId = useMemo(() => {
    const map = new Map<string, AgentTagRef>();
    for (const tag of [...knownTags, ...created, ...(catalog ?? [])]) map.set(tag.id, tag);
    return map;
  }, [knownTags, created, catalog]);
  const selected = new Set(value);
  const full = value.length >= AGENT_TAGS_MAX;
  const key = normalizeTagName(query);
  const known = useMemo(() => [...byId.values()], [byId]);
  const equivalent = key ? known.find((tag) => normalizeTagName(tag.name) === key) : undefined;

  const suggestions = key
    ? known.filter((tag) => !selected.has(tag.id) && normalizeTagName(tag.name).includes(key))
    : known.filter((tag) => !selected.has(tag.id));
  suggestions.sort((a, b) => a.name.localeCompare(b.name));
  const name = query.trim();
  const canCreate = Boolean(key) && !equivalent && name.length <= TAG_NAME_MAX;

  const options: ListboxItem[] = suggestions.map((tag, index) => ({
    value: tag.id,
    id: optionId(index),
    content: (
      <AgentTagBadge $color={tag.color} $size="md">
        {tag.name}
      </AgentTagBadge>
    ),
  }));
  if (canCreate && !full) {
    options.push({
      value: CREATE_VALUE,
      id: optionId(options.length),
      content: (
        <Row $gap={1} $wrap={false}>
          <Plus size={14} aria-hidden="true" /> Criar tag «{name}»
        </Row>
      ),
    });
  }
  const showList = open && !full && options.length > 0;
  const activeIndex = Math.min(active, Math.max(options.length - 1, 0));

  const add = (id: string) => {
    if (selected.has(id) || value.length >= AGENT_TAGS_MAX) return;
    onChange([...value, id]);
    setQuery('');
    setActive(0);
    setError(null);
  };

  const createTag = async () => {
    if (!canCreate || busy) return;
    setBusy(true);
    setError(null);
    try {
      const tag = await create.mutateAsync({ name });
      setCreated((current) => [...current, tag]);
      add(tag.id);
    } catch (failure) {
      if (errorCode(failure) === 'tag_name_conflict') {
        // Someone created an equivalent tag first: reload the catalog and link the existing one.
        const fresh = await queryClient
          .fetchQuery({ queryKey: queryKeys.agentTags, queryFn: api.listAgentTags, staleTime: 0 })
          .catch(() => undefined);
        const existing = fresh?.find((tag) => normalizeTagName(tag.name) === key);
        if (existing) add(existing.id);
        else setError('Já existe uma tag com este nome.');
      } else {
        setError(errorMessage(failure));
      }
    } finally {
      setBusy(false);
    }
  };

  const choose = (optionValue: string) => {
    if (optionValue === CREATE_VALUE) void createTag();
    else add(optionValue);
  };

  const onKeyDown = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      if (options.length === 0) return;
      event.preventDefault();
      setOpen(true);
      const step = event.key === 'ArrowDown' ? 1 : -1;
      setActive((activeIndex + step + options.length) % options.length);
    } else if (event.key === 'Enter') {
      // Never submits the form: Enter only picks the highlighted option (or the equivalent tag).
      event.preventDefault();
      const highlighted = options[activeIndex];
      if (showList && highlighted) choose(highlighted.value);
      else if (equivalent && !selected.has(equivalent.id)) add(equivalent.id);
    } else if (event.key === 'Escape' && showList) {
      event.stopPropagation();
      setOpen(false);
    }
  };

  return (
    <Stack $gap={2}>
      <Label>
        Tags
        <Input
          role="combobox"
          aria-expanded={showList}
          aria-controls={showList ? listId : undefined}
          aria-activedescendant={showList ? optionId(activeIndex) : undefined}
          aria-autocomplete="list"
          value={query}
          maxLength={TAG_NAME_MAX}
          disabled={full}
          placeholder={full ? `Limite de ${AGENT_TAGS_MAX} tags atingido` : 'Buscar ou criar tag…'}
          onChange={(event) => {
            setQuery(event.target.value);
            setActive(0);
            setOpen(true);
            setError(null);
          }}
          onFocus={() => setOpen(true)}
          onBlur={() => setOpen(false)}
          onKeyDown={onKeyDown}
        />
      </Label>
      {showList && (
        <Listbox
          id={listId}
          aria-label="Sugestões de tags"
          variant="menu"
          options={options}
          activeIndex={activeIndex}
          onActiveIndexChange={setActive}
          onChange={choose}
          $bordered
          $maxHeight={200}
          $padding={1}
        />
      )}
      {equivalent && selected.has(equivalent.id) && <Muted role="status">A tag «{equivalent.name}» já está selecionada.</Muted>}
      {value.length > 0 && (
        <Row $gap={1} role="list" aria-label="Tags selecionadas">
          {value.map((id) => {
            const tag = byId.get(id);
            if (!tag) return null;
            return (
              <span key={id} role="listitem">
                <AgentTagBadge
                  $color={tag.color}
                  $size="md"
                  removeLabel={`Remover tag ${tag.name}`}
                  onRemove={() => onChange(value.filter((other) => other !== id))}
                >
                  {tag.name}
                </AgentTagBadge>
              </span>
            );
          })}
        </Row>
      )}
      {error && <ErrorText role="alert">{error}</ErrorText>}
    </Stack>
  );
}

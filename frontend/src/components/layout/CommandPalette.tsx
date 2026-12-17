import { useQuery } from '@tanstack/react-query';
import { useEffect, useMemo, useRef, useState, type KeyboardEvent } from 'react';
import { useNavigate } from 'react-router';
import styled from 'styled-components';
import { queryKeys } from '../../hooks/useWebSocket';
import {
  NOTES_LABEL,
  NOTES_PATH,
  projectPath,
  RUNNER_PATH,
  SETTINGS_PATH,
  TEMPLATES_CREATE_LABEL,
  TEMPLATES_LABEL,
  TEMPLATES_PATH,
} from '../../routes/paths';
import { api } from '../../services/api';
import { Backdrop, Dialog, ListboxOption, Text } from '../ui';
import { useShell } from './ShellContext';

interface PaletteItem {
  id: string;
  kind: 'project' | 'navigation' | 'action';
  label: string;
  hint: string | null;
  to?: string;
  run?: () => void;
}

const Search = styled.input`
  width: 100%;
  padding: ${({ theme }) => theme.space(3)};
  border: 0;
  border-bottom: 1px solid ${({ theme }) => theme.colors.border};
  background: transparent;
  color: ${({ theme }) => theme.colors.text};
  font-size: ${({ theme }) => theme.fontSize.base};
  outline: none;
`;

const List = styled.ul`
  list-style: none;
  margin: 0;
  padding: ${({ theme }) => theme.space(1)};
  max-height: 320px;
  overflow-y: auto;
`;

const Hint = styled(Text).attrs({ $size: 'sm', $tone: 'muted', $truncate: true })``;

const Kind = styled(Text).attrs({ $size: 'xs', $tone: 'muted' })``;

const Empty = styled(Text).attrs({ as: 'li', $tone: 'muted', $size: 'md' })`
  display: block;
  padding: ${({ theme }) => theme.space(3)};
`;

interface Props {
  open: boolean;
  onClose: () => void;
}

const NAV_ITEMS: PaletteItem[] = [
  { id: 'nav-home', kind: 'navigation', label: 'Início', hint: null, to: '/' },
  { id: 'nav-notes', kind: 'navigation', label: NOTES_LABEL, hint: null, to: NOTES_PATH },
  { id: 'nav-runner', kind: 'navigation', label: 'Runner', hint: null, to: RUNNER_PATH },
  {
    id: 'nav-templates',
    kind: 'navigation',
    label: TEMPLATES_LABEL,
    hint: TEMPLATES_CREATE_LABEL,
    to: TEMPLATES_PATH,
  },
  { id: 'nav-settings', kind: 'navigation', label: 'Configurações', hint: null, to: SETTINGS_PATH },
];

const LIST_ID = 'command-palette-list';
const optionId = (index: number) => `command-palette-option-${index}`;

function normalize(value: string): string {
  return value.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '');
}

/**
 * Cmd/Ctrl-K command palette (features 037 & 038): jump to a project or an app-level page, or run a
 * contributed command (novo projeto, novo card, batch actions). Focus is trapped while open and the
 * active option is announced via `aria-activedescendant` (FR-007).
 */
export function CommandPalette({ open, onClose }: Props) {
  const navigate = useNavigate();
  const { commands } = useShell();
  const projects = useQuery({ queryKey: queryKeys.projects, queryFn: api.listProjects, enabled: open });
  const [query, setQuery] = useState('');
  const [active, setActive] = useState(0);
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (open) {
      setQuery('');
      setActive(0);
      inputRef.current?.focus();
    }
  }, [open]);

  const items = useMemo<PaletteItem[]>(() => {
    const projectItems: PaletteItem[] = (projects.data ?? []).map((p) => ({
      id: `project-${p.id}`,
      kind: 'project',
      label: p.name,
      hint: p.repo_url,
      to: projectPath(p.id),
    }));
    const actionItems: PaletteItem[] = commands.map((command) => ({
      id: `action-${command.id}`,
      kind: 'action',
      label: command.label,
      hint: command.hint ?? null,
      run: command.run,
    }));
    return [...actionItems, ...projectItems, ...NAV_ITEMS];
  }, [projects.data, commands]);

  const filtered = useMemo(() => {
    const needle = normalize(query.trim());
    if (!needle) return items;
    return items.filter(
      (item) => normalize(item.label).includes(needle) || normalize(item.hint ?? '').includes(needle),
    );
  }, [items, query]);

  if (!open) return null;

  const choose = (item: PaletteItem | undefined) => {
    if (!item) return;
    onClose();
    if (item.run) item.run();
    else if (item.to) void navigate(item.to);
  };

  const onKeyDown = (event: KeyboardEvent) => {
    if (event.key === 'Tab') {
      // Only the search input is focusable: keep focus inside the palette while it is open (FR-007).
      event.preventDefault();
      inputRef.current?.focus();
      return;
    }
    if (event.key === 'ArrowDown') {
      event.preventDefault();
      setActive((i) => Math.min(filtered.length - 1, i + 1));
    } else if (event.key === 'ArrowUp') {
      event.preventDefault();
      setActive((i) => Math.max(0, i - 1));
    } else if (event.key === 'Enter') {
      event.preventDefault();
      choose(filtered[active]);
    }
  };

  return (
    <Backdrop $placement="top" onMouseDown={onClose}>
      <Dialog
        role="dialog"
        aria-modal="true"
        aria-label="Paleta de comandos"
        $maxWidth={560}
        onMouseDown={(event) => event.stopPropagation()}
        onKeyDown={onKeyDown}
      >
        <Search
          ref={inputRef}
          role="combobox"
          aria-expanded="true"
          aria-controls={LIST_ID}
          aria-activedescendant={filtered.length > 0 ? optionId(active) : undefined}
          value={query}
          placeholder="Ir para um projeto ou rodar um comando…"
          aria-label="Buscar e executar comandos"
          onChange={(event) => {
            setQuery(event.target.value);
            setActive(0);
          }}
        />
        <List id={LIST_ID} role="listbox" aria-label="Resultados">
          {filtered.length === 0 ? (
            <Empty>Nada encontrado</Empty>
          ) : (
            filtered.map((item, index) => (
              <ListboxOption
                as="li"
                key={item.id}
                id={optionId(index)}
                role="option"
                aria-selected={index === active}
                $active={index === active}
                onMouseEnter={() => setActive(index)}
                onMouseDown={(event) => {
                  event.preventDefault();
                  choose(item);
                }}
              >
                <span>{item.label}</span>
                {item.kind !== 'action' && item.hint && <Hint>{item.hint}</Hint>}
                {item.kind === 'action' && <Kind>comando</Kind>}
              </ListboxOption>
            ))
          )}
        </List>
      </Dialog>
    </Backdrop>
  );
}

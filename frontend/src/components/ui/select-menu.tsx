import { Check, ChevronDown, Minus } from 'lucide-react';
import { useEffect, useRef, useState, type KeyboardEvent, type ReactNode } from 'react';
import styled from 'styled-components';
import { usePopoverDismiss } from './dropdown';

export interface SelectMenuOption {
  value: string;
  label: string;
  /** Secondary text (e.g. "padrão"), shown next to the label. */
  description?: string | null;
  /** Stays visible while searching, so an "all"/default option never disappears (D5). */
  pinned?: boolean;
  /**
   * Título do grupo visual da opção. Opções consecutivas com o mesmo `group` formam um grupo
   * (`role="group"` nomeado) com separador e título; sem `group`, a opção fica solta.
   */
  group?: string;
}

interface Props {
  value: string;
  options: SelectMenuOption[];
  onChange: (value: string) => void;
  ariaLabel: string;
  placeholder?: string;
  /** Show a filter field above the options (for long lists). */
  searchable?: boolean;
  /** Placeholder of the filter field. */
  searchPlaceholder?: string;
  /** Message shown when no non-pinned option matches, announced as status. */
  emptyMessage?: string;
  leading?: ReactNode;
  /** Fixed trigger width, so switching never shifts the header. */
  width?: number;
}

/** Converte um comprimento numérico em pixels; strings passam intactas. */
function cssLength(value: string | number): string {
  return typeof value === 'number' ? `${value}px` : value;
}

/** Contêiner posicionado que ancora um `MenuTrigger` e o menu que ele abre. */
export const MenuAnchor = styled.div`
  position: relative;
  min-width: 0;
`;

/** Props puramente de estilo de `MenuTrigger`. */
export interface MenuTriggerProps {
  /** Largura fixa do trigger; números são interpretados como pixels. Omitida, ajusta ao conteúdo. */
  $width?: string | number;
  /** Ocupa toda a largura do contêiner, ignorando `$width`. */
  $fullWidth?: boolean;
}

/**
 * Trigger de menu do Design System: botão com borda, fundo elevado e foco
 * visível, pronto para abrir um `DropdownMenu` ou um listbox.
 *
 * Aceita `$width` (número em pixels ou string CSS) para não deslocar o layout
 * ao trocar o conteúdo, e `$fullWidth` para ocupar a largura do `MenuAnchor`.
 */
export const MenuTrigger = styled.button<MenuTriggerProps>`
  display: inline-flex;
  align-items: center;
  gap: ${({ theme }) => theme.space(2)};
  width: ${({ $fullWidth, $width }) =>
    $fullWidth ? '100%' : $width !== undefined ? cssLength($width) : 'auto'};
  max-width: 100%;
  padding: ${({ theme }) => `${theme.space(2)} ${theme.space(2.5)}`};
  border: 1px solid ${({ theme }) => theme.colors.border};
  border-radius: ${({ theme }) => theme.radii.sm};
  background: ${({ theme }) => theme.colors.surfaceRaised};
  color: ${({ theme }) => theme.colors.text};
  cursor: pointer;
  min-height: 36px;
  svg { flex-shrink: 0; }
  &:hover { border-color: ${({ theme }) => theme.colors.primary}; }
  &:focus-visible { outline: 2px solid ${({ theme }) => theme.colors.primary}; outline-offset: 2px; }
`;

const Name = styled.span`
  flex: 1;
  min-width: 0;
  text-align: left;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
`;

const Menu = styled.div`
  position: absolute;
  top: calc(100% + 4px);
  left: 0;
  z-index: ${({ theme }) => theme.zIndex.dropdown};
  min-width: 100%;
  max-height: 320px;
  overflow-y: auto;
  padding: ${({ theme }) => theme.space(1)};
  border: 1px solid ${({ theme }) => theme.colors.border};
  border-radius: ${({ theme }) => theme.radii.sm};
  background: ${({ theme }) => theme.colors.surface};
  box-shadow: ${({ theme }) => theme.shadow};
`;

const OptionGroup = styled.div`
  margin-top: ${({ theme }) => theme.space(1)};
  padding-top: ${({ theme }) => theme.space(1)};
  border-top: 1px solid ${({ theme }) => theme.colors.border};
`;

const GroupTitle = styled.span`
  display: block;
  padding: ${({ theme }) => `${theme.space(1)} ${theme.space(2.5)}`};
  color: ${({ theme }) => theme.colors.textMuted};
  font-size: ${({ theme }) => theme.fontSize.sm};
`;

const Empty = styled.span`
  display: block;
  padding: ${({ theme }) => `${theme.space(2)} ${theme.space(2.5)}`};
  color: ${({ theme }) => theme.colors.textMuted};
  font-size: ${({ theme }) => theme.fontSize.sm};
`;

const SearchBox = styled.input`
  width: 100%;
  margin-bottom: ${({ theme }) => theme.space(1)};
  padding: ${({ theme }) => `${theme.space(1.5)} ${theme.space(2)}`};
  border: 1px solid ${({ theme }) => theme.colors.border};
  border-radius: ${({ theme }) => theme.radii.sm};
  background: ${({ theme }) => theme.colors.surfaceRaised};
  color: ${({ theme }) => theme.colors.text};
  font-size: ${({ theme }) => theme.fontSize.md};
  outline: none;
`;

/** Props puramente de estilo de `ListboxOption`. */
export interface ListboxOptionProps {
  /** Destaca a opção sob o cursor ou o foco de navegação. Padrão: `false`. */
  $active?: boolean;
}

/**
 * Opção de listbox do Design System, polimórfica: renderiza `button` por
 * padrão e aceita `as="li"` quando o menu usa uma lista semântica.
 *
 * `$active` é opcional e pinta o fundo com `theme.colors.primaryMuted`.
 */
export const ListboxOption = styled.button<ListboxOptionProps>`
  display: flex;
  align-items: center;
  gap: ${({ theme }) => theme.space(2)};
  width: 100%;
  padding: ${({ theme }) => `${theme.space(2)} ${theme.space(2.5)}`};
  border: 0;
  border-radius: ${({ theme }) => theme.radii.sm};
  background: ${({ theme, $active = false }) => ($active ? theme.colors.primaryMuted : 'transparent')};
  color: ${({ theme }) => theme.colors.text};
  text-align: left;
  cursor: pointer;
  font-size: ${({ theme }) => theme.fontSize.md};
  svg { flex-shrink: 0; }
  &:focus-visible { outline: 2px solid ${({ theme }) => theme.colors.primary}; outline-offset: -2px; }
`;

const Label = styled.span`
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
`;

const OptionText = styled.span`
  display: flex;
  flex: 1;
  flex-direction: column;
  min-width: 0;
`;

const Detail = styled.span`
  color: ${({ theme }) => theme.colors.textMuted};
  font-size: ${({ theme }) => theme.fontSize.sm};
  overflow-wrap: anywhere;
`;

const Description = styled.span`
  flex-shrink: 0;
  color: ${({ theme }) => theme.colors.textMuted};
  font-size: ${({ theme }) => theme.fontSize.sm};
`;

function normalize(value: string): string {
  return value.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '');
}

/**
 * The shared "choose one" primitive (feature 038, FR-009): a trigger opening a listbox with roving
 * keyboard focus, Escape-to-close (focus restored to the trigger) and optional search. Replaces the
 * native `<select>` and the bespoke popovers so the board header has one consistent pattern.
 */
export function SelectMenu({
  value,
  options,
  onChange,
  ariaLabel,
  placeholder = 'Selecionar',
  searchable = false,
  searchPlaceholder = 'Buscar…',
  emptyMessage = 'Nada encontrado',
  leading,
  width,
}: Props) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState('');
  const [active, setActive] = useState(0);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const menuRef = useRef<HTMLDivElement>(null);
  const searchRef = useRef<HTMLInputElement>(null);

  const close = () => {
    setOpen(false);
    setQuery('');
    setActive(0);
  };
  const dismiss = usePopoverDismiss({ open, onDismiss: close, popoverRef: menuRef, triggerRef });

  const selected = options.find((option) => option.value === value);
  const term = normalize(query.trim());
  // A pinned option ignores the search term (D5), so "all"/default stays reachable while filtering.
  const filtered = term
    ? options.filter((option) => option.pinned || normalize(option.label).includes(term))
    : options;
  // The empty state only reports unmatched non-pinned options, never the pinned one that remains.
  const matched = options.filter((option) => !option.pinned && normalize(option.label).includes(term));
  const empty = filtered.length === 0 || (term !== '' && matched.length === 0);

  // Opções consecutivas com o mesmo `group` viram um segmento; o índice segue a ordem renderizada.
  const segments = filtered.reduce<{ group?: string; options: { option: SelectMenuOption; index: number }[] }[]>(
    (acc, option, index) => {
      const last = acc[acc.length - 1];
      if (last && last.group === option.group && option.group !== undefined) last.options.push({ option, index });
      else if (last && last.group === undefined && option.group === undefined) last.options.push({ option, index });
      else acc.push({ group: option.group, options: [{ option, index }] });
      return acc;
    },
    [],
  );

  useEffect(() => {
    if (!open) return;
    if (searchable) searchRef.current?.focus();
    else menuRef.current?.querySelector<HTMLElement>('[data-option]')?.focus();
  }, [open, searchable]);

  const choose = (next: string) => {
    onChange(next);
    close();
    triggerRef.current?.focus();
  };

  const focusOption = (index: number) => {
    setActive(index);
    menuRef.current?.querySelectorAll<HTMLElement>('[data-option]')[index]?.focus();
  };

  // Arrow keys follow the rendered options: from the search field they start at the first/last option,
  // wrap at the edges, and ArrowUp on the first returns to the search field (D13).
  const move = (delta: 1 | -1) => {
    const items = Array.from(menuRef.current?.querySelectorAll<HTMLElement>('[data-option]') ?? []);
    if (items.length === 0) return;
    const current = items.indexOf(document.activeElement as HTMLElement);
    if (current === -1) {
      focusOption(delta > 0 ? 0 : items.length - 1);
      return;
    }
    if (delta < 0 && current === 0 && searchable) {
      setActive(0);
      searchRef.current?.focus();
      return;
    }
    focusOption((current + delta + items.length) % items.length);
  };

  const onMenuKeyDown = (event: KeyboardEvent) => {
    if (event.key === 'ArrowDown') {
      event.preventDefault();
      move(1);
    } else if (event.key === 'ArrowUp') {
      event.preventDefault();
      move(-1);
    }
  };

  return (
    <MenuAnchor>
      <MenuTrigger
        ref={triggerRef}
        type="button"
        $width={width}
        aria-label={ariaLabel}
        aria-haspopup="listbox"
        aria-expanded={open}
        title={selected?.label ?? placeholder}
        onClick={() => (open ? close() : setOpen(true))}
        onKeyDown={(event) => {
          if (event.key === 'ArrowDown' && !open) {
            event.preventDefault();
            setOpen(true);
          }
        }}
      >
        {leading}
        <Name>{selected?.label ?? placeholder}</Name>
        <ChevronDown size={16} aria-hidden />
      </MenuTrigger>
      {open && (
        <Menu
          ref={menuRef}
          role="listbox"
          aria-label={ariaLabel}
          tabIndex={-1}
          onKeyDown={(event) => {
            dismiss.onKeyDown(event);
            onMenuKeyDown(event);
          }}
        >
          {searchable && (
            <SearchBox
              ref={searchRef}
              type="search"
              value={query}
              placeholder={searchPlaceholder}
              aria-label={`Buscar em ${ariaLabel}`}
              onChange={(event) => {
                setQuery(event.target.value);
                setActive(0);
              }}
            />
          )}
          {segments.map((segment) => {
            const items = segment.options.map(({ option, index }) => (
              <ListboxOption
                key={option.value}
                type="button"
                role="option"
                data-option
                aria-selected={option.value === value}
                $active={index === active}
                onMouseEnter={() => setActive(index)}
                onClick={() => choose(option.value)}
              >
                <Check size={14} aria-hidden style={{ visibility: option.value === value ? 'visible' : 'hidden' }} />
                <Label>{option.label}</Label>
                {option.description && <Description>{option.description}</Description>}
              </ListboxOption>
            ));
            return segment.group === undefined ? (
              items
            ) : (
              <OptionGroup key={`group:${segment.group}`} role="group" aria-label={segment.group}>
                <GroupTitle aria-hidden>{segment.group}</GroupTitle>
                {items}
              </OptionGroup>
            );
          })}
          {empty && (
            <Empty role="status">
              {emptyMessage}
            </Empty>
          )}
        </Menu>
      )}
    </MenuAnchor>
  );
}

/** Uma opção do `MultiSelectMenu`. */
export interface MultiSelectOption {
  value: string;
  label: string;
  /** Texto secundário sob o rótulo (ex.: as ações do grupo); aceita selos. */
  description?: ReactNode;
  /** Seleção parcial: não conta como completa (`aria-checked="mixed"`, `aria-selected` falso), mostra um traço e o clique a completa. */
  partial?: boolean;
}

/** Orçamento padrão de caracteres do rótulo do gatilho do `MultiSelectMenu`. */
export const MULTI_SELECT_LABEL_BUDGET = 32;

/**
 * Resume os nomes selecionados num rótulo curto: lista quantos nomes couberem no orçamento de caracteres,
 * já contando o sufixo `+N` com o que ficou de fora. Sempre mostra ao menos o primeiro nome (o gatilho o trunca).
 */
export function summarizeSelection(labels: readonly string[], budget: number = MULTI_SELECT_LABEL_BUDGET): string {
  let shown = 1;
  while (shown < labels.length) {
    const hidden = labels.length - (shown + 1);
    const candidate = `${labels.slice(0, shown + 1).join(', ')}${hidden > 0 ? ` +${hidden}` : ''}`;
    if (candidate.length > budget) break;
    shown += 1;
  }
  const hidden = labels.length - shown;
  const text = labels.slice(0, shown).join(', ');
  return hidden > 0 ? `${text} +${hidden}` : text;
}

interface MultiProps {
  /** Valores selecionados. */
  values: readonly string[];
  options: readonly MultiSelectOption[];
  /** Recebe a nova lista de valores (ordem das opções) a cada alternância. */
  onChange: (values: string[]) => void;
  ariaLabel: string;
  placeholder?: string;
  /** Orçamento de caracteres do rótulo antes do `+N`. */
  labelBudget?: number;
}

/**
 * Select de seleção múltipla: gatilho com os nomes escolhidos (`+N` quando passam do orçamento) e um
 * listbox `aria-multiselectable` que permanece aberto ao alternar opções. Setas movem o foco,
 * Enter/Espaço alternam e Esc fecha devolvendo o foco ao gatilho.
 */
export function MultiSelectMenu({
  values,
  options,
  onChange,
  ariaLabel,
  placeholder = 'Selecionar',
  labelBudget = MULTI_SELECT_LABEL_BUDGET,
}: MultiProps) {
  const [open, setOpen] = useState(false);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const menuRef = useRef<HTMLDivElement>(null);
  const close = () => setOpen(false);
  const dismiss = usePopoverDismiss({ open, onDismiss: close, popoverRef: menuRef, triggerRef });

  const selected = options.filter((option) => values.includes(option.value));
  const names = selected.map((option) => (option.partial ? `${option.label} (parcial)` : option.label));
  const summary = selected.length > 0 ? summarizeSelection(names, labelBudget) : placeholder;

  useEffect(() => {
    if (open) menuRef.current?.querySelector<HTMLElement>('[data-option]')?.focus();
  }, [open]);

  const toggle = (value: string) => {
    const next = new Set(values);
    if (next.has(value)) next.delete(value);
    else next.add(value);
    onChange(options.filter((option) => next.has(option.value)).map((option) => option.value));
  };

  const move = (delta: 1 | -1) => {
    const items = Array.from(menuRef.current?.querySelectorAll<HTMLElement>('[data-option]') ?? []);
    if (items.length === 0) return;
    const current = items.indexOf(document.activeElement as HTMLElement);
    const index = current === -1 ? (delta > 0 ? 0 : items.length - 1) : (current + delta + items.length) % items.length;
    items[index]?.focus();
  };

  return (
    <MenuAnchor>
      <MenuTrigger
        ref={triggerRef}
        type="button"
        $fullWidth
        aria-label={ariaLabel}
        aria-haspopup="listbox"
        aria-expanded={open}
        title={names.length > 0 ? names.join(', ') : placeholder}
        onClick={() => setOpen((current) => !current)}
        onKeyDown={(event) => {
          if (event.key === 'ArrowDown' && !open) {
            event.preventDefault();
            setOpen(true);
          }
        }}
      >
        <Name>{summary}</Name>
        <ChevronDown size={16} aria-hidden />
      </MenuTrigger>
      {open && (
        <Menu
          ref={menuRef}
          role="listbox"
          aria-label={ariaLabel}
          aria-multiselectable
          tabIndex={-1}
          onKeyDown={(event) => {
            dismiss.onKeyDown(event);
            if (event.key === 'ArrowDown') {
              event.preventDefault();
              move(1);
            } else if (event.key === 'ArrowUp') {
              event.preventDefault();
              move(-1);
            }
          }}
        >
          {options.map((option) => {
            const isSelected = values.includes(option.value);
            return (
              <ListboxOption
                key={option.value}
                type="button"
                role="option"
                data-option
                aria-selected={isSelected && !option.partial}
                aria-checked={option.partial ? 'mixed' : undefined}
                onClick={() => toggle(option.value)}
              >
                {option.partial ? (
                  <Minus size={14} aria-hidden />
                ) : (
                  <Check size={14} aria-hidden style={{ visibility: isSelected ? 'visible' : 'hidden' }} />
                )}
                <OptionText>
                  <span>{option.label}</span>
                  {option.description && <Detail>{option.description}</Detail>}
                </OptionText>
              </ListboxOption>
            );
          })}
        </Menu>
      )}
    </MenuAnchor>
  );
}

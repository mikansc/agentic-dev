import { Check, ChevronDown } from 'lucide-react';
import { useEffect, useRef, useState, type KeyboardEvent, type ReactNode } from 'react';
import styled from 'styled-components';
import { usePopoverDismiss } from './dropdown';

export interface SelectMenuOption {
  value: string;
  label: string;
  /** Secondary text (e.g. "padrão"), shown next to the label. */
  description?: string | null;
}

interface Props {
  value: string;
  options: SelectMenuOption[];
  onChange: (value: string) => void;
  ariaLabel: string;
  placeholder?: string;
  /** Show a filter field above the options (for long lists). */
  searchable?: boolean;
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
  gap: 8px;
  width: ${({ $fullWidth, $width }) =>
    $fullWidth ? '100%' : $width !== undefined ? cssLength($width) : 'auto'};
  max-width: 100%;
  padding: 8px 10px;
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
  padding: 4px;
  border: 1px solid ${({ theme }) => theme.colors.border};
  border-radius: ${({ theme }) => theme.radii.sm};
  background: ${({ theme }) => theme.colors.surface};
  box-shadow: ${({ theme }) => theme.shadow};
`;

const SearchBox = styled.input`
  width: 100%;
  margin-bottom: 4px;
  padding: 6px 8px;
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
  gap: 8px;
  width: 100%;
  padding: 8px 10px;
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
  const filtered = query ? options.filter((option) => normalize(option.label).includes(normalize(query))) : options;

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

  const move = (delta: number) => {
    setActive((current) => {
      const next = Math.min(filtered.length - 1, Math.max(0, current + delta));
      menuRef.current?.querySelectorAll<HTMLElement>('[data-option]')[next]?.focus();
      return next;
    });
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
              value={query}
              placeholder="Buscar…"
              aria-label={`Buscar em ${ariaLabel}`}
              onChange={(event) => {
                setQuery(event.target.value);
                setActive(0);
              }}
            />
          )}
          {filtered.length === 0 ? (
            <Description>Nada encontrado</Description>
          ) : (
            filtered.map((option, index) => (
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
            ))
          )}
        </Menu>
      )}
    </MenuAnchor>
  );
}

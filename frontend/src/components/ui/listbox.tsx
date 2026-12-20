import { useState, type HTMLAttributes, type ReactNode } from 'react';
import styled, { css } from 'styled-components';
import { useRovingTabIndex } from '../../hooks/useRovingTabIndex';
import { ChoiceCard } from './form';
import { PlainList } from './list';
import { ListboxOption } from './select-menu';

/** Uma opção do `Listbox`. */
export interface ListboxItem {
  /** Valor estável devolvido por `onChange`. */
  value: string;
  /** Conteúdo visível e nome acessível da opção. */
  content: ReactNode;
  /** Desabilita a opção, mantendo-a visível e fora da navegação por setas. */
  disabled?: boolean;
  /** ID de um texto auxiliar fora do grupo, associado via `aria-describedby`. */
  describedBy?: string;
  /** ID do elemento `role="option"`, usado por `aria-activedescendant`. */
  id?: string;
}

/** Props de `Listbox`. */
export interface ListboxProps extends Omit<HTMLAttributes<HTMLUListElement>, 'onChange' | 'children'> {
  /** Opções na ordem de exibição; a navegação por setas segue essa ordem. */
  options: readonly ListboxItem[];
  /** Valor selecionado no modo com roving `tabIndex`. */
  value?: string | null;
  /** Valores selecionados no modo de seleção múltipla; marca `aria-multiselectable`. */
  selectedValues?: readonly string[];
  /** Recebe o valor da opção escolhida por clique ou Enter/Espaço (e por setas na seleção única). */
  onChange?: (value: string) => void;
  /**
   * Índice ativo no modo `combobox`/`aria-activedescendant`: o foco permanece
   * fora da lista e as opções não entram na ordem de tabulação.
   */
  activeIndex?: number;
  /** Recebe o índice sob o mouse no modo `aria-activedescendant`. */
  onActiveIndexChange?: (index: number) => void;
  /** `card` usa `ChoiceCard`; `menu` usa `ListboxOption` como `<li>`. Padrão: `card`. */
  variant?: 'card' | 'menu';
  /** Espaçamento entre opções em passos de 4px (`theme.space`). */
  $gap?: number;
  /** Adiciona contorno e raio de painel ao redor da lista. */
  $bordered?: boolean;
  /** Altura máxima; números são interpretados como pixels e habilitam rolagem vertical. */
  $maxHeight?: string | number;
  /** Padding interno em passos de 4px (`theme.space`). */
  $padding?: number;
}

const ListboxRoot = styled(PlainList)<{ $padding?: number }>`
  ${({ $padding, theme }) =>
    $padding !== undefined &&
    css`
      padding: ${theme.space($padding)};
    `}
`;

/**
 * Lista de opções com `role="listbox"` e `role="option"` no owned tree.
 *
 * Sem `activeIndex`, usa roving `tabIndex` com setas, `Home` e `End` (pulando
 * desabilitadas): na seleção única ativa automaticamente o item focado, como
 * `RadioGroup`; com `selectedValues` (multi-seleção), apenas move o foco,
 * alternando seleção só por clique, `Enter` ou `Espaço`. Com `activeIndex`,
 * opera como popup de combobox: o foco permanece no campo e as opções apenas
 * expõem `id`/`aria-selected` para `aria-activedescendant`.
 */
export function Listbox({
  options,
  value = null,
  selectedValues,
  onChange,
  activeIndex,
  onActiveIndexChange,
  variant = 'card',
  $gap,
  $bordered,
  $maxHeight,
  $padding,
  ...rest
}: ListboxProps) {
  const activeDescendant = activeIndex !== undefined;
  const isMulti = selectedValues !== undefined;
  const selectedValuesSet = selectedValues ? new Set(selectedValues) : null;
  const [focusedValue, setFocusedValue] = useState<string | null>(null);
  const firstSelectedIndex = activeDescendant
    ? -1
    : isMulti
      ? options.findIndex((option) => !option.disabled && selectedValuesSet!.has(option.value))
      : options.findIndex((option) => option.value === value);
  const focusedIndex =
    !activeDescendant && isMulti && focusedValue !== null
      ? options.findIndex((option) => !option.disabled && option.value === focusedValue)
      : -1;
  const selectedIndex = focusedIndex !== -1 ? focusedIndex : firstSelectedIndex;
  const roving = useRovingTabIndex({
    count: options.length,
    selectedIndex,
    isDisabled: (index) => options[index]?.disabled ?? false,
    onSelect: (index) => {
      const option = options[index];
      if (!option || option.disabled) return;
      if (isMulti) {
        setFocusedValue(option.value);
        return;
      }
      onChange?.(option.value);
    },
  });

  return (
    <ListboxRoot
      {...rest}
      role="listbox"
      aria-multiselectable={selectedValues ? true : undefined}
      $gap={$gap}
      $bordered={$bordered}
      $maxHeight={$maxHeight}
      $padding={$padding}
    >
      {options.map((option, index) => {
        const selected = activeDescendant
          ? index === activeIndex
          : (selectedValuesSet ? selectedValuesSet.has(option.value) : option.value === value);
        const active = activeDescendant ? index === activeIndex : selected;
        const tabIndex = activeDescendant ? -1 : roving.getTabIndex(index);

        if (variant === 'menu') {
          return (
            <ListboxOption
              as="li"
              key={option.id ?? option.value}
              id={option.id}
              ref={roving.setItemRef(index)}
              role="option"
              aria-selected={selected}
              aria-disabled={option.disabled || undefined}
              aria-describedby={option.describedBy}
              tabIndex={tabIndex}
              $active={active}
              onClick={
                activeDescendant || option.disabled ? undefined : () => onChange?.(option.value)
              }
              onFocus={isMulti && !activeDescendant ? () => setFocusedValue(option.value) : undefined}
              onMouseEnter={activeDescendant ? () => onActiveIndexChange?.(index) : undefined}
              onMouseDown={
                activeDescendant
                  ? (event) => {
                      event.preventDefault();
                      if (!option.disabled) onChange?.(option.value);
                    }
                  : undefined
              }
              onKeyDown={
                activeDescendant
                  ? undefined
                  : (event) => {
                      if (event.key === 'Enter' || event.key === ' ') {
                        event.preventDefault();
                        if (!option.disabled) onChange?.(option.value);
                        return;
                      }
                      roving.handleKeyDown(event, index);
                    }
              }
            >
              {option.content}
            </ListboxOption>
          );
        }

        return (
          <li key={option.id ?? option.value} role="presentation">
            <ChoiceCard
              ref={roving.setItemRef(index)}
              type="button"
              id={option.id}
              role="option"
              aria-selected={selected}
              aria-describedby={option.describedBy}
              tabIndex={tabIndex}
              $selected={active}
              $disabled={option.disabled}
              disabled={option.disabled}
              onClick={activeDescendant || option.disabled ? undefined : () => onChange?.(option.value)}
              onFocus={isMulti && !activeDescendant ? () => setFocusedValue(option.value) : undefined}
              onMouseEnter={activeDescendant ? () => onActiveIndexChange?.(index) : undefined}
              onMouseDown={
                activeDescendant
                  ? (event) => {
                      event.preventDefault();
                      if (!option.disabled) onChange?.(option.value);
                    }
                  : undefined
              }
              onKeyDown={activeDescendant ? undefined : (event) => roving.handleKeyDown(event, index)}
            >
              {option.content}
            </ChoiceCard>
          </li>
        );
      })}
    </ListboxRoot>
  );
}

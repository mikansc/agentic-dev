import { useRef, type HTMLAttributes, type KeyboardEvent, type ReactNode } from 'react';
import styled, { css } from 'styled-components';

/** Uma opção do `SegmentedControl`. */
export interface SegmentedOption {
  /** Valor estável devolvido por `onChange`. */
  value: string;
  /** Conteúdo visível do segmento. */
  label: ReactNode;
  /** Desabilita apenas este segmento, mantendo-o visível. */
  disabled?: boolean;
}

/** Props de `SegmentedControl`. */
export interface SegmentedControlProps extends Omit<HTMLAttributes<HTMLDivElement>, 'onChange' | 'children'> {
  /** Opções na ordem de exibição; a navegação por setas segue essa ordem. */
  options: readonly SegmentedOption[];
  /** Valor selecionado (modo controlado). */
  value: string;
  /** Recebe o `value` da opção escolhida por clique ou pelas setas. */
  onChange: (value: string) => void;
}

const SegmentedGroup = styled.div`
  display: inline-flex;
  gap: ${({ theme }) => theme.space(0.5)};
  padding: ${({ theme }) => theme.space(0.5)};
  border: 1px solid ${({ theme }) => theme.colors.border};
  border-radius: ${({ theme }) => theme.radii.sm};
  background: ${({ theme }) => theme.colors.bg};
`;

interface SegmentButtonProps {
  $active: boolean;
}

const SegmentButton = styled.button<SegmentButtonProps>`
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: ${({ theme }) => theme.space(1)};
  padding: ${({ theme }) => `${theme.space(1)} ${theme.space(2.5)}`};
  border-radius: ${({ theme }) => theme.radii.sm};
  border: 1px solid transparent;
  background: transparent;
  color: ${({ theme }) => theme.colors.textMuted};
  font-family: ${({ theme }) => theme.font.body};
  font-size: ${({ theme }) => theme.fontSize.sm};
  line-height: 1.4;
  white-space: nowrap;
  cursor: pointer;
  transition: border-color ${({ theme }) => theme.transition.fast}, background ${({ theme }) => theme.transition.fast},
    color ${({ theme }) => theme.transition.fast};
  &:hover:not(:disabled) { color: ${({ theme }) => theme.colors.text}; }
  &:focus-visible {
    outline: 2px solid ${({ theme }) => theme.colors.primary};
    outline-offset: 1px;
  }
  &:disabled { opacity: 0.5; cursor: not-allowed; }
  ${({ $active, theme }) =>
    $active &&
    css`
      background: ${theme.colors.primaryMuted};
      border-color: ${theme.colors.primary};
      color: ${theme.colors.text};
    `}
`;

/**
 * Alternador segmentado acessível, aderente à *Cobalt Focus Rule*.
 *
 * O contêiner expõe `role="radiogroup"` e cada opção `role="radio"` com
 * `aria-checked` e roving `tabIndex` (apenas a opção ativa entra na ordem de
 * tabulação). `ArrowRight` e `ArrowLeft` navegam circularmente, pulando opções
 * desabilitadas, e selecionam a opção focada. O estado ativo usa
 * `primaryMuted` como fundo e `1px solid primary` como borda — nunca o
 * preenchimento sólido reservado ao CTA principal.
 */
export function SegmentedControl({ options, value, onChange, ...rest }: SegmentedControlProps) {
  const buttons = useRef<Array<HTMLButtonElement | null>>([]);
  const enabledIndexes = options
    .map((option, index) => (option.disabled ? -1 : index))
    .filter((index) => index >= 0);
  const selectedIndex = options.findIndex((option) => option.value === value && !option.disabled);
  const firstEnabled = enabledIndexes[0];
  const rovingIndex = selectedIndex >= 0 ? selectedIndex : firstEnabled;

  function focusAndSelect(index: number) {
    const option = options[index];
    if (!option || option.disabled) return;
    buttons.current[index]?.focus();
    onChange(option.value);
  }

  function move(from: number, step: 1 | -1) {
    if (enabledIndexes.length === 0) return;
    const position = enabledIndexes.indexOf(from);
    const base = position === -1 ? 0 : position;
    const nextPosition = (base + step + enabledIndexes.length) % enabledIndexes.length;
    const nextIndex = enabledIndexes[nextPosition];
    if (nextIndex === undefined) return;
    focusAndSelect(nextIndex);
  }

  function handleKeyDown(event: KeyboardEvent<HTMLButtonElement>, index: number) {
    if (event.key === 'ArrowRight') {
      event.preventDefault();
      move(index, 1);
    } else if (event.key === 'ArrowLeft') {
      event.preventDefault();
      move(index, -1);
    }
  }

  return (
    <SegmentedGroup role="radiogroup" {...rest}>
      {options.map((option, index) => (
        <SegmentButton
          key={option.value}
          ref={(element) => {
            buttons.current[index] = element;
          }}
          type="button"
          role="radio"
          aria-checked={option.value === value}
          tabIndex={index === rovingIndex ? 0 : -1}
          disabled={option.disabled}
          $active={option.value === value}
          onClick={() => onChange(option.value)}
          onKeyDown={(event) => handleKeyDown(event, index)}
        >
          {option.label}
        </SegmentButton>
      ))}
    </SegmentedGroup>
  );
}

import type { HTMLAttributes, ReactNode } from 'react';
import { useRovingTabIndex } from '../../hooks/useRovingTabIndex';
import { ChoiceCard } from './form';
import { Stack } from './layout';

/** Uma opção do `RadioGroup`. */
export interface RadioGroupOption<T> {
  /** Valor estável devolvido por `onChange`. */
  value: T;
  /** Conteúdo visível e nome acessível da opção. */
  label: ReactNode;
  /** Desabilita a opção, mantendo-a visível e fora da navegação por setas. */
  disabled?: boolean;
  /** ID de um texto auxiliar fora do grupo, associado via `aria-describedby`. */
  describedBy?: string;
}

/** Props de `RadioGroup`. */
export interface RadioGroupProps<T> extends Omit<HTMLAttributes<HTMLDivElement>, 'onChange' | 'children'> {
  /** Opções na ordem de exibição; a navegação por setas segue essa ordem. */
  options: readonly RadioGroupOption<T>[];
  /** Valor selecionado (modo controlado). */
  value: T;
  /** Recebe o valor da opção escolhida por clique, setas, `Home` ou `End`. */
  onChange: (value: T) => void;
  /** Espaçamento vertical em passos de 4px (`theme.space`). Padrão: `1`. */
  $gap?: number;
}

/**
 * Grupo de escolha única construído com `ChoiceCard` e `useRovingTabIndex`.
 *
 * O contêiner expõe `role="radiogroup"` e o owned tree contém apenas os botões
 * `role="radio"`: dicas e links auxiliares ficam fora do grupo (as dicas são
 * associadas via `aria-describedby`). Apenas a opção ativa entra na ordem de
 * tabulação; setas, `Home` e `End` movem foco e seleção, pulando desabilitadas.
 */
export function RadioGroup<T>({ options, value, onChange, $gap = 1, ...rest }: RadioGroupProps<T>) {
  const selectedIndex = options.findIndex((option) => Object.is(option.value, value));
  const roving = useRovingTabIndex({
    count: options.length,
    selectedIndex,
    isDisabled: (index) => options[index]?.disabled ?? false,
    onSelect: (index) => {
      const option = options[index];
      if (option) onChange(option.value);
    },
  });

  return (
    <Stack $gap={$gap} {...rest} role="radiogroup">
      {options.map((option, index) => {
        const selected = Object.is(option.value, value);
        return (
          <ChoiceCard
            key={index}
            ref={roving.setItemRef(index)}
            type="button"
            role="radio"
            aria-checked={selected}
            aria-describedby={option.describedBy}
            tabIndex={roving.getTabIndex(index)}
            $selected={selected}
            $disabled={option.disabled}
            disabled={option.disabled}
            onClick={() => onChange(option.value)}
            onKeyDown={(event) => roving.handleKeyDown(event, index)}
          >
            {option.label}
          </ChoiceCard>
        );
      })}
    </Stack>
  );
}

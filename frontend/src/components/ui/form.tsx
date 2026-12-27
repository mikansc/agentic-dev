import {
  useEffect,
  useRef,
  useState,
  type ButtonHTMLAttributes,
  type ChangeEvent,
  type InputHTMLAttributes,
  type KeyboardEvent,
  type ReactNode,
} from 'react';
import { Search, X } from 'lucide-react';
import styled, { css } from 'styled-components';
import { down } from '../../styles/theme';

/** Props puramente de estilo compartilhadas pelos campos de texto. */
export interface FieldStyleProps {
  /**
   * Usa a família monoespaçada do tema. O padrão varia por campo: `false` em
   * `Input` e `true` em `TextArea`.
   */
  $mono?: boolean;
}

/** Estilo recuado comum aos campos de formulário. */
const fieldStyles = css`
  width: 100%;
  padding: ${({ theme }) => `${theme.space(2)} ${theme.space(2.5)}`};
  border-radius: ${({ theme }) => theme.radii.sm};
  border: 1px solid ${({ theme }) => theme.colors.border};
  background: ${({ theme }) => theme.colors.bg};
  color: ${({ theme }) => theme.colors.text};
  &:focus { outline: none; border-color: ${({ theme }) => theme.colors.primary}; }
  &:disabled { opacity: 0.5; cursor: not-allowed; }
`;

/**
 * Campo de texto de uma linha com o estilo recuado do Design System.
 *
 * `$mono` alterna entre a fonte monoespaçada e a fonte de interface; o padrão é
 * `false` para preservar a tipografia proporcional dos formulários existentes.
 * O foco destaca a borda com `Blueprint Cobalt` e o estado desabilitado aplica
 * `opacity: 0.5` com cursor bloqueado.
 */
export const Input = styled.input<FieldStyleProps>`
  ${fieldStyles};
  font-family: ${({ $mono = false, theme }) => ($mono ? theme.font.mono : theme.font.body)};
`;

/**
 * Área de texto multilinha, monoespaçada em 13px por padrão.
 *
 * Mantém `$mono = true` para preservar todos os editores de prompt/PRD que já
 * consomem `TextArea`. Com `$mono={false}` a fonte passa a ser a de interface,
 * sem alterar o tamanho de 13px. Redimensiona apenas na vertical e herda o
 * contrato de foco e de estado desabilitado de `Input`.
 */
export const TextArea = styled.textarea<FieldStyleProps>`
  ${fieldStyles};
  resize: vertical;
  font-family: ${({ $mono = true, theme }) => ($mono ? theme.font.mono : theme.font.body)};
  font-size: ${({ theme }) => theme.fontSize.md};
`;

/** Tamanho de `Select`: `sm` compacto ou `md` padrão. */
export type SelectSize = 'sm' | 'md';

/** Props puramente de estilo de `Select`. */
export interface SelectStyleProps {
  /** `sm` reduz padding e fonte; `md` mantém o campo padrão. Padrão: `md`. */
  $size?: SelectSize;
  /** Ocupa toda a largura disponível. Padrão: largura automática. */
  $fullWidth?: boolean;
  /** Garante o alvo de toque (`theme.touchTarget`) como altura mínima em telas até `sm`. Padrão: desligado. */
  $touchTarget?: boolean;
}

/**
 * Seletor nativo com o mesmo contrato de foco e de estado desabilitado dos
 * campos de texto.
 *
 * Mantém o `<select>` nativo para preservar teclado, mobile e leitores de
 * tela. O foco usa `Blueprint Cobalt`; `$size="sm"` compacta o controle e
 * `$fullWidth` estica para 100% da coluna.
 * `$touchTarget` aplica `min-height` de `theme.touchTarget` em `down('sm')`, sem
 * afetar os seletores que não o pedem.
 */
export const Select = styled.select<SelectStyleProps>`
  ${fieldStyles};
  width: ${({ $fullWidth }) => ($fullWidth ? '100%' : 'auto')};
  font-family: ${({ theme }) => theme.font.body};
  cursor: pointer;
  ${({ $size = 'md', theme }) =>
    $size === 'sm'
      ? css`
          padding: ${theme.space(1)} ${theme.space(2)};
          font-size: ${theme.fontSize.sm};
        `
      : css`
          font-size: ${theme.fontSize.base};
        `}
  ${({ $touchTarget, theme }) =>
    $touchTarget &&
    css`
      ${down('sm')} {
        min-height: ${theme.touchTarget};
      }
    `}
`;

/** Props de `SearchInput`; o valor pode ser controlado ou não controlado. */
export interface SearchInputProps
  extends Omit<InputHTMLAttributes<HTMLInputElement>, 'type' | 'value' | 'defaultValue' | 'onChange'> {
  /** Valor controlado. Quando omitido, o componente mantém o próprio estado. */
  value?: string;
  /** Valor inicial no modo não controlado. */
  defaultValue?: string;
  /** Recebe o novo valor a cada digitação, limpeza por botão ou `Escape`. */
  onValueChange?: (value: string) => void;
  /** Chamado quando o valor é limpo pelo botão ou por `Escape`. */
  onClear?: () => void;
  /** Nome acessível do botão de limpar. Padrão: `Limpar busca`. */
  clearLabel?: string;
  /** Exibe o botão de limpar quando há valor. Padrão: `true`. */
  showClearButton?: boolean;
}

const SearchRoot = styled.div`
  position: relative;
  display: flex;
  align-items: center;
  width: 100%;
`;

const SearchIcon = styled.span`
  position: absolute;
  left: 10px;
  display: inline-flex;
  color: ${({ theme }) => theme.colors.textMuted};
  pointer-events: none;
`;

const SearchField = styled(Input)<{ $hasClear: boolean }>`
  padding-left: ${({ theme }) => theme.space(8.5)};
  padding-right: ${({ $hasClear, theme }) => ($hasClear ? theme.space(8.5) : theme.space(2.5))};
`;

const ClearButton = styled.button`
  position: absolute;
  right: 6px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 22px;
  height: 22px;
  padding: 0;
  border: none;
  border-radius: ${({ theme }) => theme.radii.sm};
  background: transparent;
  color: ${({ theme }) => theme.colors.textMuted};
  cursor: pointer;
  &:hover:not(:disabled) { color: ${({ theme }) => theme.colors.text}; }
  &:focus-visible {
    outline: 2px solid ${({ theme }) => theme.colors.primary};
    outline-offset: 1px;
  }
  &:disabled { opacity: 0.5; cursor: not-allowed; }
`;

/**
 * Campo de busca com ícone e limpeza acessível.
 *
 * Aceita `value` (controlado) ou `defaultValue`/uso interno (não controlado).
 * `Escape` limpa o valor sem submeter o formulário e consome o evento para
 * não fechar overlays; o botão de limpar, quando visível, tem nome acessível e
 * devolve o foco ao campo.
 */
export function SearchInput({
  value,
  defaultValue = '',
  onValueChange,
  onClear,
  clearLabel = 'Limpar busca',
  showClearButton = true,
  disabled,
  onKeyDown,
  ...rest
}: SearchInputProps) {
  const controlled = value !== undefined;
  const [internalValue, setInternalValue] = useState(defaultValue);
  const currentValue = controlled ? value : internalValue;
  const inputRef = useRef<HTMLInputElement>(null);
  const canClear = showClearButton && currentValue !== '';

  function commit(nextValue: string) {
    if (!controlled) setInternalValue(nextValue);
    onValueChange?.(nextValue);
  }

  function clear() {
    commit('');
    onClear?.();
    inputRef.current?.focus();
  }

  function handleKeyDown(event: KeyboardEvent<HTMLInputElement>) {
    onKeyDown?.(event);
    if (event.defaultPrevented) return;
    if (event.key === 'Escape' && currentValue !== '') {
      event.preventDefault();
      event.stopPropagation();
      clear();
    }
  }

  return (
    <SearchRoot>
      <SearchIcon aria-hidden="true">
        <Search size={14} />
      </SearchIcon>
      <SearchField
        {...rest}
        ref={inputRef}
        type="search"
        value={currentValue}
        disabled={disabled}
        $hasClear={canClear}
        onChange={(event: ChangeEvent<HTMLInputElement>) => commit(event.target.value)}
        onKeyDown={handleKeyDown}
      />
      {canClear && (
        <ClearButton type="button" aria-label={clearLabel} disabled={disabled} onClick={clear}>
          <X size={14} aria-hidden="true" />
        </ClearButton>
      )}
    </SearchRoot>
  );
}

/**
 * Rótulo em coluna: o texto fica acima do controle, em 12px e na cor
 * secundária, mantendo `htmlFor` e o aninhamento nativo de `<label>`.
 */
export const Label = styled.label`
  display: flex;
  flex-direction: column;
  gap: ${({ theme }) => theme.space(1)};
  font-size: ${({ theme }) => theme.fontSize.sm};
  color: ${({ theme }) => theme.colors.textMuted};
`;

/**
 * Agrupador semântico de campos com `<legend>` de 12px na cor secundária.
 *
 * Remove a moldura nativa do `<fieldset>`, preservando o agrupamento para
 * leitores de tela e formulários longos.
 */
export const Fieldset = styled.fieldset`
  display: flex;
  flex-direction: column;
  gap: ${({ theme }) => theme.space(3)};
  min-width: 0;
  margin: 0;
  padding: 0;
  border: none;
  & > legend {
    padding: 0;
    margin-bottom: ${({ theme }) => theme.space(1)};
    font-size: ${({ theme }) => theme.fontSize.sm};
    font-weight: 500;
    color: ${({ theme }) => theme.colors.textMuted};
  }
`;

/** Número de colunas de `FormGrid`. */
export type FormGridColumns = 2 | 3;

/** Props de `FormGrid`. */
export interface FormGridProps {
  /** Colunas em telas largas. Padrão: `2`. */
  $columns?: FormGridColumns;
}

/**
 * Grade de formulário com duas ou três colunas que colapsa para uma única
 * coluna em telas de até 640px.
 */
export const FormGrid = styled.div<FormGridProps>`
  display: grid;
  grid-template-columns: repeat(${({ $columns = 2 }) => $columns}, minmax(0, 1fr));
  gap: ${({ theme }) => theme.space(3)};
  ${down('sm')} {
    grid-template-columns: 1fr;
  }
`;

const FieldHint = styled.span`
  display: block;
  margin-top: ${({ theme }) => theme.space(0.5)};
  font-size: ${({ theme }) => theme.fontSize.sm};
  color: ${({ theme }) => theme.colors.textMuted};
`;

const ChoiceFieldLabel = styled.label`
  display: inline-flex;
  align-items: flex-start;
  gap: ${({ theme }) => theme.space(2)};
  font-size: ${({ theme }) => theme.fontSize.md};
  line-height: 1.4;
  color: ${({ theme }) => theme.colors.text};
  cursor: pointer;
`;

const CheckboxInput = styled.input.attrs({ type: 'checkbox' })`
  flex-shrink: 0;
  width: 15px;
  height: 15px;
  margin: ${({ theme }) => theme.space(0.25)} 0 0;
  accent-color: ${({ theme }) => theme.colors.primary};
  cursor: pointer;
  &:focus-visible {
    outline: 2px solid ${({ theme }) => theme.colors.primary};
    outline-offset: 2px;
  }
  &:disabled { cursor: not-allowed; }
`;

/** Props de `CheckboxField`. */
export interface CheckboxFieldProps extends Omit<InputHTMLAttributes<HTMLInputElement>, 'type'> {
  /** Texto principal exibido ao lado da caixa. */
  label: ReactNode;
  /** Ajuda opcional abaixo do rótulo, em 12px na cor secundária. */
  description?: ReactNode;
  /** Estado parcial (ex.: grupo com só parte dos itens marcados); só vale enquanto `checked` for falso. */
  indeterminate?: boolean;
}

/**
 * Caixa de seleção nativa com rótulo clicável e dica opcional.
 *
 * Mantém `getByRole('checkbox')`, clique e `Space` nativos, além do foco
 * visível em `Blueprint Cobalt`. `indeterminate` liga o estado parcial nativo
 * (`aria-checked="mixed"` para leitores de tela).
 */
export function CheckboxField({ label, description, indeterminate = false, ...rest }: CheckboxFieldProps) {
  const inputRef = useRef<HTMLInputElement>(null);
  // `indeterminate` exists only as a DOM property, so it is synced after each render.
  useEffect(() => {
    if (inputRef.current) inputRef.current.indeterminate = indeterminate && !rest.checked;
  }, [indeterminate, rest.checked]);
  return (
    <ChoiceFieldLabel>
      <CheckboxInput ref={inputRef} {...rest} />
      <span>
        {label}
        {description && <FieldHint>{description}</FieldHint>}
      </span>
    </ChoiceFieldLabel>
  );
}

const RadioInput = styled.input.attrs({ type: 'radio' })`
  flex-shrink: 0;
  width: 15px;
  height: 15px;
  margin: ${({ theme }) => theme.space(0.25)} 0 0;
  accent-color: ${({ theme }) => theme.colors.primary};
  cursor: pointer;
  &:focus-visible {
    outline: 2px solid ${({ theme }) => theme.colors.primary};
    outline-offset: 2px;
  }
  &:disabled { cursor: not-allowed; }
`;

/** Props puramente de estilo de `RadioField`. */
export interface RadioFieldStyleProps {
  /**
   * Ativa o visual de opção de `QuestionCard`: quando definido (inclusive
   * `false`), reserva a borda e o padding; `true` pinta a borda de
   * `Blueprint Cobalt`. Quando omitido, o campo espelha `CheckboxField`.
   */
  $selected?: boolean;
}

/** Props de `RadioField`; aceita os atributos nativos de `<input type="radio">`. */
export interface RadioFieldProps
  extends Omit<InputHTMLAttributes<HTMLInputElement>, 'type'>,
    RadioFieldStyleProps {
  /** Texto principal exibido ao lado do botão de rádio. */
  label: ReactNode;
  /** Ajuda opcional abaixo do rótulo, em 12px na cor secundária. */
  description?: ReactNode;
}

const RadioFieldLabel = styled(ChoiceFieldLabel)<RadioFieldStyleProps>`
  ${({ $selected, theme }) =>
    $selected !== undefined &&
    css`
      padding: ${theme.space(1)} ${theme.space(1.5)};
      border: 1px solid ${$selected ? theme.colors.primary : 'transparent'};
      border-radius: ${theme.radii.sm};
      transition: border-color ${theme.transition.fast};
    `}
`;

/**
 * Botão de rádio nativo com rótulo clicável e dica opcional.
 *
 * Espelha `CheckboxField`/`SwitchField` e mantém `getByRole('radio')`, o
 * agrupamento por `name`, a seleção por clique e `Space`, além do foco visível
 * em `Blueprint Cobalt`. `$selected` é apenas visual: o consumidor informa o
 * estado marcado via `checked` e usa `$selected` para pintar a borda de opção
 * do `QuestionCard`.
 */
export function RadioField({ label, description, $selected, ...rest }: RadioFieldProps) {
  return (
    <RadioFieldLabel $selected={$selected}>
      <RadioInput {...rest} />
      <span>
        {label}
        {description && <FieldHint>{description}</FieldHint>}
      </span>
    </RadioFieldLabel>
  );
}

const SwitchInput = styled.input.attrs({ type: 'checkbox', role: 'switch' })`
  appearance: none;
  -webkit-appearance: none;
  position: relative;
  flex-shrink: 0;
  width: 34px;
  height: 20px;
  margin: 0;
  border-radius: ${({ theme }) => theme.radii.pill};
  border: 1px solid ${({ theme }) => theme.colors.border};
  background: ${({ theme }) => theme.colors.surfaceRaised};
  cursor: pointer;
  transition: border-color ${({ theme }) => theme.transition.fast}, background ${({ theme }) => theme.transition.fast};
  &::before {
    content: '';
    position: absolute;
    top: 2px;
    left: 2px;
    width: 14px;
    height: 14px;
    border-radius: ${({ theme }) => theme.radii.full};
    background: ${({ theme }) => theme.colors.textMuted};
    transition: transform ${({ theme }) => theme.transition.fast}, background ${({ theme }) => theme.transition.fast};
  }
  &:checked {
    background: ${({ theme }) => theme.colors.primaryMuted};
    border-color: ${({ theme }) => theme.colors.primary};
  }
  &:checked::before {
    transform: translateX(14px);
    background: ${({ theme }) => theme.colors.primary};
  }
  &:focus-visible {
    outline: 2px solid ${({ theme }) => theme.colors.primary};
    outline-offset: 2px;
  }
  &:disabled { opacity: 0.5; cursor: not-allowed; }
`;

/** Props de `SwitchField`. */
export interface SwitchFieldProps extends Omit<InputHTMLAttributes<HTMLInputElement>, 'type' | 'role'> {
  /** Texto principal exibido ao lado do trilho. */
  label: ReactNode;
  /** Ajuda opcional abaixo do rótulo, em 12px na cor secundária. */
  description?: ReactNode;
}

/**
 * Interruptor construído sobre `<input type="checkbox" role="switch">`.
 *
 * Trilho e knob são desenhados com `appearance: none`, sem perder o
 * comportamento nativo: clique e `Space` alternam o estado, o foco visível usa
 * `Blueprint Cobalt` e o estado desabilitado aplica opacidade 0.5.
 */
export function SwitchField({ label, description, ...rest }: SwitchFieldProps) {
  return (
    <ChoiceFieldLabel>
      <SwitchInput {...rest} />
      <span>
        {label}
        {description && <FieldHint>{description}</FieldHint>}
      </span>
    </ChoiceFieldLabel>
  );
}

/** Tom semântico de `ChoiceCard`; `default` usa a borda neutra. */
export type ChoiceCardTone = 'default' | 'primary' | 'info' | 'success' | 'warning' | 'danger';

/** Props puramente de estilo de `ChoiceCard`. */
export interface ChoiceCardStyleProps {
  /** Destaca a escolha com fundo `primaryMuted` e borda `Blueprint Cobalt`. */
  $selected?: boolean;
  /** Cor da borda por tom semântico. Padrão: `default` (borda neutra). */
  $tone?: ChoiceCardTone;
  /** Renderiza o cartão em estado visual desabilitado (útil com `as="label"`). */
  $disabled?: boolean;
}

/** Props de `ChoiceCard`; aceita os atributos nativos de `<button>` e polimorfismo. */
export type ChoiceCardProps = ButtonHTMLAttributes<HTMLButtonElement> & ChoiceCardStyleProps;

/**
 * Cartão de escolha clicável, com borda e fundo — nunca preenchimento sólido
 * de CTA.
 *
 * `$tone` colore apenas a borda; `$selected` troca o fundo para `primaryMuted`
 * e a borda para `Blueprint Cobalt`. Aceita `as={Link}` para renderizar como
 * link sem herdar o sublinhado global e mantém o comportamento de botão quando
 * usado como padrão.
 */
export const ChoiceCard = styled.button<ChoiceCardStyleProps>`
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: ${({ theme }) => theme.space(1)};
  width: 100%;
  padding: ${({ theme }) => theme.space(3)};
  border-radius: ${({ theme }) => theme.radii.md};
  border: 1px solid ${({ theme }) => theme.colors.border};
  border-color: ${({ $tone = 'default', theme }) => ($tone === 'default' ? theme.colors.border : theme.colors[$tone])};
  background: ${({ theme }) => theme.colors.surface};
  color: ${({ theme }) => theme.colors.text};
  font: inherit;
  text-align: left;
  text-decoration: none;
  cursor: pointer;
  transition: border-color ${({ theme }) => theme.transition.fast}, background ${({ theme }) => theme.transition.fast};
  ${({ $disabled, theme }) =>
    !$disabled &&
    css`
      &:hover:not(:disabled) {
        border-color: ${theme.colors.primary};
        background: ${theme.colors.surfaceRaised};
      }
    `}
  &:focus-visible {
    outline: 2px solid ${({ theme }) => theme.colors.primary};
    outline-offset: 2px;
  }
  &:disabled { opacity: 0.5; cursor: not-allowed; }
  ${({ $disabled }) =>
    $disabled &&
    css`
      opacity: 0.5;
      cursor: not-allowed;
    `}
  ${({ $selected, theme }) =>
    $selected &&
    css`
      border-color: ${theme.colors.primary};
      background: ${theme.colors.primaryMuted};
    `}
`;

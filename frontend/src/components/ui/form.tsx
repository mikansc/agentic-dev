import { useRef, useState, type ChangeEvent, type InputHTMLAttributes, type KeyboardEvent } from 'react';
import { Search, X } from 'lucide-react';
import styled, { css } from 'styled-components';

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
  padding: 8px 10px;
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
}

/**
 * Seletor nativo com o mesmo contrato de foco e de estado desabilitado dos
 * campos de texto.
 *
 * Mantém o `<select>` nativo para preservar teclado, mobile e leitores de
 * tela. O foco usa `Blueprint Cobalt`; `$size="sm"` compacta o controle e
 * `$fullWidth` estica para 100% da coluna.
 */
export const Select = styled.select<SelectStyleProps>`
  ${fieldStyles};
  width: ${({ $fullWidth }) => ($fullWidth ? '100%' : 'auto')};
  font-family: ${({ theme }) => theme.font.body};
  cursor: pointer;
  ${({ $size = 'md', theme }) =>
    $size === 'sm'
      ? css`
          padding: 4px 8px;
          font-size: ${theme.fontSize.sm};
        `
      : css`
          font-size: ${theme.fontSize.base};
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
  padding-left: 34px;
  padding-right: ${({ $hasClear }) => ($hasClear ? '34px' : '10px')};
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
  gap: 4px;
  font-size: ${({ theme }) => theme.fontSize.sm};
  color: ${({ theme }) => theme.colors.textMuted};
`;

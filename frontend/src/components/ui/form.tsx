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

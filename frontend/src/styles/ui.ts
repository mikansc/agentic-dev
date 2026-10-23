import styled, { css } from 'styled-components';

export const Button = styled.button<{ $variant?: 'primary' | 'ghost' | 'danger' }>`
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 6px 12px;
  border-radius: ${({ theme }) => theme.radii.sm};
  border: 1px solid ${({ theme }) => theme.colors.border};
  background: ${({ theme }) => theme.colors.surfaceRaised};
  cursor: pointer;
  transition: border-color 0.15s, background 0.15s;
  &:hover:not(:disabled) { border-color: ${({ theme }) => theme.colors.primary}; }
  &:disabled { opacity: 0.5; cursor: not-allowed; }
  ${({ $variant, theme }) =>
    $variant === 'primary' &&
    css`
      background: ${theme.colors.primary};
      border-color: ${theme.colors.primary};
      color: #0b0e14;
      font-weight: 600;
    `}
  ${({ $variant, theme }) =>
    $variant === 'ghost' &&
    css`
      background: transparent;
      border-color: transparent;
      color: ${theme.colors.textMuted};
      &:hover:not(:disabled) { color: ${theme.colors.text}; }
    `}
  ${({ $variant, theme }) =>
    $variant === 'danger' &&
    css`
      color: ${theme.colors.danger};
      &:hover:not(:disabled) { border-color: ${theme.colors.danger}; }
    `}
`;

const field = css`
  width: 100%;
  padding: 8px 10px;
  border-radius: ${({ theme }) => theme.radii.sm};
  border: 1px solid ${({ theme }) => theme.colors.border};
  background: ${({ theme }) => theme.colors.bg};
  &:focus { outline: none; border-color: ${({ theme }) => theme.colors.primary}; }
`;

export const Input = styled.input`${field}`;
export const TextArea = styled.textarea`
  ${field};
  resize: vertical;
  font-family: ${({ theme }) => theme.font.mono};
  font-size: 13px;
`;

export const Label = styled.label`
  display: flex;
  flex-direction: column;
  gap: 4px;
  font-size: 12px;
  color: ${({ theme }) => theme.colors.textMuted};
`;

export const Panel = styled.section`
  background: ${({ theme }) => theme.colors.surface};
  border: 1px solid ${({ theme }) => theme.colors.border};
  border-radius: ${({ theme }) => theme.radii.md};
  padding: ${({ theme }) => theme.space(4)};
`;

export const Row = styled.div<{ $gap?: number; $justify?: string }>`
  display: flex;
  align-items: center;
  gap: ${({ $gap = 2, theme }) => theme.space($gap)};
  justify-content: ${({ $justify = 'flex-start' }) => $justify};
  flex-wrap: wrap;
`;

export const Muted = styled.span`
  color: ${({ theme }) => theme.colors.textMuted};
  font-size: 12px;
`;

export const ErrorText = styled.p`
  color: ${({ theme }) => theme.colors.danger};
  margin: 0;
  font-size: 13px;
`;

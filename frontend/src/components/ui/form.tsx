import styled, { css } from 'styled-components';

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
  font-size: ${({ theme }) => theme.fontSize.md};
`;

export const Label = styled.label`
  display: flex;
  flex-direction: column;
  gap: 4px;
  font-size: ${({ theme }) => theme.fontSize.sm};
  color: ${({ theme }) => theme.colors.textMuted};
`;

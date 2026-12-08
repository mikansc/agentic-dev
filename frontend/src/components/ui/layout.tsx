import styled from 'styled-components';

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

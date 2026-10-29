import { ArrowLeft } from 'lucide-react';
import { Link } from 'react-router';
import styled from 'styled-components';
import { projectPath } from '../../routes/paths';
import type { Idea } from '../../types/api';

const Header = styled.header`
  display: flex;
  flex-direction: column;
  gap: 6px;
  h2 { margin: 0; font-size: 18px; overflow-wrap: anywhere; }
`;

const Back = styled(Link)`
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 12px;
  color: ${({ theme }) => theme.colors.textMuted};
  text-decoration: none;
  &:hover { color: ${({ theme }) => theme.colors.text}; }
`;

/** Back link to the ideas list and the idea's title; status and actions live in `IdeaSideCard`. */
export function IdeaHeader({ idea }: { idea: Idea }) {
  return (
    <Header>
      <Back to={projectPath(idea.project_id, 'discover')}>
        <ArrowLeft size={12} aria-hidden /> Ideias
      </Back>
      <h2>{idea.title}</h2>
    </Header>
  );
}

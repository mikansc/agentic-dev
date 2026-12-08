import { ArrowLeft } from 'lucide-react';
import { Link } from 'react-router';
import styled from 'styled-components';
import { projectPath } from '../../routes/paths';
import type { Idea } from '../../types/api';
import { PageHeader } from '../ui';

const Back = styled(Link)`
  display: inline-flex;
  align-items: center;
  gap: 4px;
  color: ${({ theme }) => theme.colors.textMuted};
  text-decoration: none;
  &:hover { color: ${({ theme }) => theme.colors.text}; }
`;

/** Back link to the ideas list and the idea's title; status and actions live in `IdeaSideCard`. */
export function IdeaHeader({ idea }: { idea: Idea }) {
  return (
    <PageHeader
      backLink={
        <Back to={projectPath(idea.project_id, 'discover')}>
          <ArrowLeft size={12} aria-hidden /> Ideias
        </Back>
      }
      title={idea.title}
    />
  );
}

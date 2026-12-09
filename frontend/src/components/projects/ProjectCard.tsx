import { FolderGit2 } from 'lucide-react';
import { Link } from 'react-router';
import styled from 'styled-components';
import { projectPath } from '../../routes/paths';
import type { Project } from '../../types/api';
import { Badge, Muted } from '../ui';

const Card = styled(Link)`
  display: flex;
  flex-direction: column;
  gap: ${({ theme }) => theme.space(1)};
  padding: ${({ theme }) => theme.space(3)};
  border: 1px solid ${({ theme }) => theme.colors.border};
  border-radius: ${({ theme }) => theme.radii.md};
  background: ${({ theme }) => theme.colors.surface};
  color: inherit;
  text-decoration: none;
  transition: border-color ${({ theme }) => theme.transition.fast};
  &:hover {
    border-color: ${({ theme }) => theme.colors.primary};
  }
`;

const Head = styled.span`
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: ${({ theme }) => theme.space(2)};
  min-width: 0;
`;

const Name = styled.span`
  display: inline-flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
  font-size: ${({ theme }) => theme.fontSize.base};
  font-weight: 600;
  color: ${({ theme }) => theme.colors.text};
  svg { flex: none; color: ${({ theme }) => theme.colors.textMuted}; }
  span { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
`;

const Description = styled.p`
  margin: 0;
  color: ${({ theme }) => theme.colors.textMuted};
  font-size: ${({ theme }) => theme.fontSize.sm};
  line-height: 1.45;
`;

interface Props {
  project: Project;
  /** Marks a project the user opened recently. */
  recent?: boolean;
}

/** One project of the home portfolio: a link to its board with its repository and a recency tag. */
export function ProjectCard({ project, recent = false }: Props) {
  return (
    <Card to={projectPath(project.id)}>
      <Head>
        <Name>
          <FolderGit2 size={16} aria-hidden />
          <span>{project.name}</span>
        </Name>
        {recent && <Badge $tone="primary">Recente</Badge>}
      </Head>
      <Muted $mono>{project.repo_url}</Muted>
      {project.description?.trim() && <Description>{project.description}</Description>}
    </Card>
  );
}

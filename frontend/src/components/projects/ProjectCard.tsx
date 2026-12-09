import { FolderGit2 } from 'lucide-react';
import { Link } from 'react-router';
import styled from 'styled-components';
import { projectPath } from '../../routes/paths';
import type { Project, ProjectOperations } from '../../types/api';
import { Badge, Muted } from '../ui';
import { ProjectStatusChip } from './ProjectStatusChip';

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
  /** Live per-project status (feature 038); omitted when unknown. */
  status?: ProjectOperations;
}

/** One project of the home portfolio: a link to its board with its repository, live status and a recency tag. */
export function ProjectCard({ project, recent = false, status }: Props) {
  return (
    <Card to={projectPath(project.id)}>
      <Head>
        <Name>
          <FolderGit2 size={16} aria-hidden />
          <span>{project.name}</span>
        </Name>
        {/* Neutral, not cobalt: "recency" is a category, not system state (Cobalt Focus Rule). */}
        {recent && <Badge $tone="neutral">Recente</Badge>}
      </Head>
      <Muted $mono>{project.repo_url}</Muted>
      {project.description?.trim() && <Description>{project.description}</Description>}
      {status && (
        <ProjectStatusChip running={status.running} queued={status.queued} failed={status.failed} />
      )}
    </Card>
  );
}

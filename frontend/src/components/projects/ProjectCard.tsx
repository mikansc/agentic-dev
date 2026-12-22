import { FolderGit2 } from 'lucide-react';
import { Link } from 'react-router';
import styled from 'styled-components';
import { projectPath } from '../../routes/paths';
import { repositorySummaryLabel } from '../../services/projectRepositories';
import type { Project, ProjectOperations } from '../../types/api';
import { Badge, ChoiceCard, Muted, Row, Text } from '../ui';
import { ProjectStatusChip } from './ProjectStatusChip';

interface Props {
  project: Project;
  /** Marks a project the user opened recently. */
  recent?: boolean;
  /** Live per-project status (feature 038); omitted when unknown. */
  status?: ProjectOperations;
}

/** One project of the home portfolio: a link to its board with its repository, live status and a recency tag. */
const ProjectChoiceCard = styled(ChoiceCard)`
  align-items: stretch;
`;

export function ProjectCard({ project, recent = false, status }: Props) {
  const repoSummary = repositorySummaryLabel(project);
  return (
    <ProjectChoiceCard as={Link} to={projectPath(project.id)}>
      <Row $justify="space-between" $wrap={false}>
        <Row $wrap={false} $minWidth={0}>
          <FolderGit2 size={16} aria-hidden />
          <Text $size="base" $weight={600} $truncate>
            {project.name}
          </Text>
        </Row>
        {/* Neutral, not cobalt: "recency" is a category, not system state (Cobalt Focus Rule). */}
        {recent && <Badge $tone="neutral">Recente</Badge>}
      </Row>
      {repoSummary && (
        <Muted $mono title={project.repositories.map((r) => r.label).join(', ')}>
          {repoSummary}
        </Muted>
      )}
      {project.description?.trim() && (
        <Muted as="p">
          {project.description}
        </Muted>
      )}
      {status && (
        <ProjectStatusChip running={status.running} queued={status.queued} failed={status.failed} />
      )}
    </ProjectChoiceCard>
  );
}

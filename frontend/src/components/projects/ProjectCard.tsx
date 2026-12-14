import { FolderGit2 } from 'lucide-react';
import { Link } from 'react-router';
import { projectPath } from '../../routes/paths';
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
export function ProjectCard({ project, recent = false, status }: Props) {
  return (
    <ChoiceCard as={Link} to={projectPath(project.id)} style={{ alignItems: 'stretch' }}>
      <Row $justify="space-between" $wrap={false}>
        <Row $wrap={false} style={{ minWidth: 0 }}>
          <FolderGit2 size={16} aria-hidden />
          <Text $size="base" $weight={600} $truncate>
            {project.name}
          </Text>
        </Row>
        {/* Neutral, not cobalt: "recency" is a category, not system state (Cobalt Focus Rule). */}
        {recent && <Badge $tone="neutral">Recente</Badge>}
      </Row>
      <Muted $mono>{project.repo_url}</Muted>
      {project.description?.trim() && (
        <Muted as="p" style={{ margin: 0 }}>
          {project.description}
        </Muted>
      )}
      {status && (
        <ProjectStatusChip running={status.running} queued={status.queued} failed={status.failed} />
      )}
    </ChoiceCard>
  );
}

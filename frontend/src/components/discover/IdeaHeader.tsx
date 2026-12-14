import { ArrowLeft } from 'lucide-react';
import { projectPath } from '../../routes/paths';
import type { Idea } from '../../types/api';
import { IconLink, PageHeader } from '../ui';

/** Back link to the ideas list and the idea's title; status and actions live in `IdeaSideCard`. */
export function IdeaHeader({ idea }: { idea: Idea }) {
  return (
    <PageHeader
      backLink={
        <IconLink $tone="muted" $size="sm" to={projectPath(idea.project_id, 'discover')}>
          <ArrowLeft size={12} aria-hidden /> Ideias
        </IconLink>
      }
      title={idea.title}
    />
  );
}

import { ArrowLeft } from 'lucide-react';
import { useLocation } from 'react-router';
import { discoverBackPath } from '../../routes/paths';
import type { Idea } from '../../types/api';
import { IconLink, PageHeader } from '../ui';

/** Back link to the ideas list and the idea's title; status and actions live in `IdeaSideCard`. */
export function IdeaHeader({ idea }: { idea: Idea }) {
  const { state } = useLocation();
  return (
    <PageHeader
      backLink={
        <IconLink $tone="muted" $size="sm" to={discoverBackPath(idea.project_id, state)}>
          <ArrowLeft size={12} aria-hidden /> Ideias
        </IconLink>
      }
      title={idea.title}
    />
  );
}

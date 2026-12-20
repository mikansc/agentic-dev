import { CircleDot } from 'lucide-react';
import { useContext, type SyntheticEvent } from 'react';
import { githubIssueUrl } from '../../services/githubIssue';
import { primaryRepoUrl } from '../../services/projectRepositories';
import { ProjectContext } from '../layout/ProjectContext';
import { IconLink, Text } from '../ui';

function stopCardInteraction(event: SyntheticEvent) {
  event.stopPropagation();
}

/**
 * Displays `Closes #XXX` for a card linked to a GitHub issue, linking to the issue when the
 * enclosing project has a GitHub repository URL and falling back to plain text otherwise (D6).
 */
export function CardIssueRef({ issueNumber }: { issueNumber: number | null }) {
  const project = useContext(ProjectContext)?.project;
  const repoUrl = project ? primaryRepoUrl(project) : undefined;
  if (issueNumber === null || !Number.isSafeInteger(issueNumber) || issueNumber <= 0) {
    return null;
  }

  const label = `Closes #${issueNumber}`;
  const href = repoUrl ? githubIssueUrl(repoUrl, issueNumber) : null;

  if (href) {
    return (
      <IconLink
        href={href}
        external
        $size="sm"
        onPointerDown={stopCardInteraction}
        onClick={stopCardInteraction}
        onKeyDown={stopCardInteraction}
      >
        <CircleDot size={12} aria-hidden /> {label}
      </IconLink>
    );
  }

  return (
    <Text $size="sm" $tone="muted">
      <CircleDot size={12} aria-hidden /> {label}
    </Text>
  );
}

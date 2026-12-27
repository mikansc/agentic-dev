import { CircleDot } from 'lucide-react';
import { useContext, type SyntheticEvent } from 'react';
import { githubIssueUrl } from '../../services/githubIssue';
import { primaryRepoUrl } from '../../services/projectRepositories';
import type { CardIssueRefData } from '../../types/api';
import { ProjectContext } from '../layout/ProjectContext';
import { IconLink, Text } from '../ui';

function stopCardInteraction(event: SyntheticEvent) {
  event.stopPropagation();
}

/**
 * Displays `Closes #XXX` for a card linked to a GitHub issue, linking to the issue in the card's
 * repository (D7) or falling back to the project's primary repository URL / plain text.
 */
export function CardIssueRef({
  issueNumber,
  issue,
  repositorySlug,
}: {
  issueNumber: number | null;
  issue?: CardIssueRefData | null;
  repositorySlug?: string | null;
}) {
  const project = useContext(ProjectContext)?.project;
  const repoUrl = repositorySlug
    ? `https://github.com/${repositorySlug}`
    : project
      ? primaryRepoUrl(project)
      : undefined;
  if (issueNumber === null || !Number.isSafeInteger(issueNumber) || issueNumber <= 0) {
    return null;
  }

  const label = `Closes #${issueNumber}`;
  const href = issue?.url ?? (repoUrl ? githubIssueUrl(repoUrl, issueNumber) : null);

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

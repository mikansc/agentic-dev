import type { GitHubIssue } from '../../types/api';

/** The composer's text for an issue. The title goes first: the idea takes its title from the first line. */
export function formatIssueIdea({
  title,
  repository,
  number,
  html_url,
  body,
}: Pick<GitHubIssue, 'title' | 'repository' | 'number' | 'html_url' | 'body'>): string {
  const heading = `${title}\n${repository}#${number}\n${html_url}`;
  return body?.trim() ? `${heading}\n\n${body}` : heading;
}

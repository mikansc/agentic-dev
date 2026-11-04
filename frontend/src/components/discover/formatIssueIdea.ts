import type { GitHubIssue } from '../../types/api';

/** The composer's text for an issue. The title goes first: the idea takes its title from the first line. */
export function formatIssueIdea({ title, html_url, body }: Pick<GitHubIssue, 'title' | 'html_url' | 'body'>): string {
  const heading = `${title}\n${html_url}`;
  return body?.trim() ? `${heading}\n\n${body}` : heading;
}

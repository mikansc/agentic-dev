import { repoWebUrl } from './repoUrl';

const GITHUB_ISSUE_PLAIN_RE = /^#?([1-9][0-9]*)$/;
const GITHUB_ISSUE_URL_RE =
  /^https:\/\/github\.com\/[A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+\/issues\/([1-9][0-9]*)(?:\/)?(?:[?#].*)?$/;
const GITHUB_WEB_REPO_RE = /^https:\/\/github\.com\/[A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+$/;

export interface ParsedGitHubIssue {
  value: number | null;
  error: string | null;
}

const INVALID_ISSUE_MESSAGE = 'Informe um número positivo (ex.: 123 ou #123) ou uma URL de issue do GitHub.';

/** Normalizes user input (`123`, `#123`, GitHub issue URL, or blank) to a positive issue number or null. */
export function parseGitHubIssueInput(raw: string): ParsedGitHubIssue {
  const text = raw.trim();
  if (!text) return { value: null, error: null };

  const match = GITHUB_ISSUE_PLAIN_RE.exec(text) ?? GITHUB_ISSUE_URL_RE.exec(text);
  if (!match) return { value: null, error: INVALID_ISSUE_MESSAGE };

  const issueNumber = Number(match[1]);
  if (!Number.isSafeInteger(issueNumber) || issueNumber <= 0) {
    return { value: null, error: INVALID_ISSUE_MESSAGE };
  }
  return { value: issueNumber, error: null };
}

/** Returns the trimmed GitHub issue URL when `raw` is a valid issue URL so the backend can check owner/repo. */
export function githubIssueUrlInput(raw: string): string | null {
  const text = raw.trim();
  return GITHUB_ISSUE_URL_RE.test(text) ? text : null;
}

/** Builds the browser URL for a GitHub issue from HTTPS or SSH `repoUrl`, returning null for non-GitHub repos. */
export function githubIssueUrl(repoUrl: string, issueNumber: number): string | null {
  if (!Number.isSafeInteger(issueNumber) || issueNumber <= 0) return null;
  const webUrl = repoWebUrl(repoUrl.trim());
  if (!GITHUB_WEB_REPO_RE.test(webUrl)) return null;
  return `${webUrl}/issues/${issueNumber}`;
}

const GITHUB_SSH = /^git@github\.com:(.+?)(?:\.git)?\/?$/;
const GITHUB_HTTPS = /^(https:\/\/github\.com\/.+?)(?:\.git)?\/?$/;

/** Browser URL of a repository: SSH remotes become their https://github.com page. Unknown formats pass through. */
export function repoWebUrl(repoUrl: string): string {
  const path = GITHUB_SSH.exec(repoUrl)?.[1];
  if (path) return `https://github.com/${path}`;
  return GITHUB_HTTPS.exec(repoUrl)?.[1] ?? repoUrl;
}

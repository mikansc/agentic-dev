import { useQuery } from '@tanstack/react-query';
import { api } from '../services/api';
import { queryKeys } from './useWebSocket';

/**
 * The personal account and the organizations where the GitHub App is installed (D3).
 *
 * `retry: false` is intentional: the page offers an explicit "Tentar de novo"
 * so a transient failure never blocks the user behind automatic retries (D14).
 */
export function useGitHubOwners() {
  return useQuery({ queryKey: queryKeys.githubOwners, queryFn: api.listGitHubOwners, retry: false });
}

/**
 * `.gitignore` templates and licenses GitHub accepts for a new repository (D5).
 *
 * Same policy as `RepoPicker`: no automatic retry, with a manual retry action
 * next to the error (D14).
 */
export function useGitHubRepoOptions() {
  return useQuery({ queryKey: queryKeys.githubRepoOptions, queryFn: api.getGitHubRepoOptions, retry: false });
}

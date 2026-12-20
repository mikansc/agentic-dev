import type { Project, ProjectRepository } from '../types/api';

/**
 * The project's first active repository link, in display order.
 *
 * Legacy single-repository surfaces (cards, epics, lists and clone labels) still use it until
 * per-repository planning reaches them; the API guarantees at least one active link per project.
 */
export function primaryRepository(project: Project): ProjectRepository | undefined {
  return project.repositories[0];
}

/** URL of the first active link, or undefined when the project has no repositories. */
export function primaryRepoUrl(project: Project): string | undefined {
  return primaryRepository(project)?.repo_url;
}

/** Default branch of the first active link, defaulting to `main` when absent. */
export function primaryDefaultBranch(project: Project): string {
  return primaryRepository(project)?.default_branch ?? 'main';
}

/** Labels of the active links, for compact portfolio displays. */
export function repositoryLabels(project: Project): string[] {
  return project.repositories.map((repository) => repository.label);
}

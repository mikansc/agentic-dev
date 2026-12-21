import type { DecisionRepository } from '../../types/api';
import { Badge, Row } from '../ui';

export function formatRepositoryLabel(repo: DecisionRepository): string {
  return repo.unlinked ? `${repo.label} (desvinculado)` : repo.label;
}

export function formatDecisionRepositories(repositories: DecisionRepository[]): string {
  if (repositories.length === 0) return 'Projeto';
  return repositories.map(formatRepositoryLabel).join(', ');
}

/** Chips of the repositories a decision version impacts, or "Projeto" for a project-level conceptual decision. */
export function RepositoryChips({ repositories }: { repositories: DecisionRepository[] }) {
  return (
    <Row as="span" $inline $gap={1} aria-label="Repositórios">
      {repositories.length === 0 ? (
        <Badge $variant="outline">Projeto</Badge>
      ) : (
        repositories.map((repo) => (
          <Badge key={repo.id} $variant="outline" $tone={repo.unlinked ? 'warning' : undefined}>
            {formatRepositoryLabel(repo)}
          </Badge>
        ))
      )}
    </Row>
  );
}

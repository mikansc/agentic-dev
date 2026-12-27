import { useQuery } from '@tanstack/react-query';
import { ExternalLink, Lock, RefreshCw } from 'lucide-react';
import { useMemo, useState } from 'react';
import { queryKeys } from '../../hooks/useWebSocket';
import { api, errorMessage, isGitHubAuthorizationRequired } from '../../services/api';
import type { GitHubRepository } from '../../types/api';
import { GitHubReauthorize } from '../auth/GitHubReauthorize';
import {
  Badge,
  Button,
  EmptyState,
  ErrorText,
  IconLink,
  Listbox,
  LoadingState,
  Muted,
  Row,
  SearchInput,
  type ListboxItem,
} from '../ui';

interface Props {
  /** Selected repositories, in the order they were picked. */
  value: readonly GitHubRepository[];
  onChange: (repos: GitHubRepository[]) => void;
  /** Allows several repositories; `false` replaces the selection with the clicked one. */
  multiple?: boolean;
}

/** Repositories the user can access through the GitHub App; there is no free-text URL (FR-027). */
export function RepoPicker({ value, onChange, multiple = true }: Props) {
  const [filter, setFilter] = useState('');
  const repos = useQuery({ queryKey: queryKeys.githubRepositories, queryFn: api.listGitHubRepositories, retry: false });
  const visible = useMemo(() => {
    const needle = filter.trim().toLowerCase();
    return (repos.data?.repositories ?? []).filter((repo) => repo.full_name.toLowerCase().includes(needle));
  }, [repos.data, filter]);

  const selectedNames = useMemo(() => new Set(value.map((repo) => repo.full_name)), [value]);

  if (repos.isPending) return <LoadingState label="Carregando repositórios do GitHub…" />;
  if (repos.error && isGitHubAuthorizationRequired(repos.error)) {
    return <GitHubReauthorize message="Para listar seus repositórios, reautorize o GitHub." />;
  }
  if (repos.error) {
    return (
      <Row>
        <ErrorText role="alert">{errorMessage(repos.error)}</ErrorText>
        <Button type="button" onClick={() => void repos.refetch()}>
          Tentar de novo
        </Button>
      </Row>
    );
  }

  const options: ListboxItem[] = visible.map((repo) => ({
    value: repo.full_name,
    content: (
      <Row $wrap={false} $justify="space-between" $fullWidth>
        <span>{repo.full_name}</span>
        {repo.private && (
          <Badge $tone="neutral" $size="sm">
            <Lock size={11} aria-hidden /> privado
          </Badge>
        )}
      </Row>
    ),
  }));

  const pick = (fullName: string) => {
    const repo = visible.find((candidate) => candidate.full_name === fullName);
    if (!repo) return;
    if (!multiple) {
      onChange([repo]);
      return;
    }
    onChange(selectedNames.has(fullName) ? value.filter((item) => item.full_name !== fullName) : [...value, repo]);
  };

  const remove = (fullName: string) => {
    onChange(value.filter((repo) => repo.full_name !== fullName));
  };

  return (
    <>
      {value.length > 0 && (
        <Row $gap={1.5} role="group" aria-label="Repositórios selecionados">
          {value.map((repo) => (
            <Badge
              key={repo.full_name}
              $tone="primary"
              $variant="outline"
              $mono
              onRemove={() => remove(repo.full_name)}
              removeLabel={`Remover ${repo.full_name}`}
            >
              {repo.full_name}
            </Badge>
          ))}
        </Row>
      )}
      <Row>
        <SearchInput
          aria-label="Buscar repositório"
          placeholder="Buscar por nome"
          value={filter}
          onValueChange={setFilter}
        />
        <Button type="button" title="Atualizar lista" aria-label="Atualizar lista" onClick={() => void repos.refetch()}>
          <RefreshCw size={14} aria-hidden />
        </Button>
      </Row>
      {visible.length === 0 ? (
        <EmptyState title="Nenhum repositório encontrado." />
      ) : (
        <Listbox
          $maxHeight={220}
          $bordered
          aria-label="Repositórios"
          options={options}
          value={multiple ? null : (value[0]?.full_name ?? null)}
          selectedValues={multiple ? value.map((repo) => repo.full_name) : undefined}
          onChange={pick}
        />
      )}
      {repos.data.truncated && <Muted>Mostrando os primeiros 1.000 repositórios. Use a busca.</Muted>}
      <IconLink href={repos.data.install_url}>
        Não encontrou? Instale ou configure o app no GitHub <ExternalLink size={12} aria-hidden />
      </IconLink>
    </>
  );
}

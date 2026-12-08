import { useQuery } from '@tanstack/react-query';
import { ExternalLink, Lock, RefreshCw } from 'lucide-react';
import { useMemo, useState } from 'react';
import styled from 'styled-components';
import { api, errorMessage, isGitHubAuthorizationRequired } from '../../services/api';
import type { GitHubRepository } from '../../types/api';
import { GitHubReauthorize } from '../common/GitHubReauthorize';
import {
  Badge,
  Button,
  ChoiceCard,
  EmptyState,
  ErrorText,
  LoadingState,
  Muted,
  Row,
  SearchInput,
  SmartLink,
} from '../ui';

const List = styled.ul`
  list-style: none;
  margin: 0;
  padding: 0;
  max-height: 220px;
  overflow: auto;
  border: 1px solid ${({ theme }) => theme.colors.border};
  border-radius: ${({ theme }) => theme.radii.sm};
`;

const InstallLink = styled(SmartLink)`
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: ${({ theme }) => theme.fontSize.sm};
  color: ${({ theme }) => theme.colors.primary};
`;

interface Props {
  value: GitHubRepository | null;
  onChange: (repo: GitHubRepository) => void;
}

/** Repositories the user can access through the GitHub App; there is no free-text URL (FR-027). */
export function RepoPicker({ value, onChange }: Props) {
  const [filter, setFilter] = useState('');
  const repos = useQuery({ queryKey: ['githubRepositories'], queryFn: api.listGitHubRepositories, retry: false });
  const visible = useMemo(() => {
    const needle = filter.trim().toLowerCase();
    return (repos.data?.repositories ?? []).filter((repo) => repo.full_name.toLowerCase().includes(needle));
  }, [repos.data, filter]);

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

  return (
    <>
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
        <List role="listbox" aria-label="Repositórios">
          {visible.map((repo) => {
            const selected = value?.full_name === repo.full_name;
            return (
              <li key={repo.full_name}>
                <ChoiceCard
                  type="button"
                  role="option"
                  aria-selected={selected}
                  $selected={selected}
                  onClick={() => onChange(repo)}
                >
                  <Row $wrap={false} $justify="space-between" style={{ width: '100%' }}>
                    <span>{repo.full_name}</span>
                    {repo.private && (
                      <Badge $tone="neutral" $size="sm">
                        <Lock size={11} aria-hidden /> privado
                      </Badge>
                    )}
                  </Row>
                </ChoiceCard>
              </li>
            );
          })}
        </List>
      )}
      {repos.data.truncated && <Muted>Mostrando os primeiros 1.000 repositórios. Use a busca.</Muted>}
      <InstallLink href={repos.data.install_url}>
        Não encontrou? Instale ou configure o app no GitHub <ExternalLink size={12} aria-hidden />
      </InstallLink>
    </>
  );
}

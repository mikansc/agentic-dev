import { useQuery } from '@tanstack/react-query';
import { ExternalLink, Lock, RefreshCw } from 'lucide-react';
import { useMemo, useState } from 'react';
import styled from 'styled-components';
import { api, errorMessage, githubLoginUrl, isGitHubAuthorizationRequired } from '../../services/api';
import { Button, ErrorText, Input, Muted, Row } from '../../styles/ui';
import type { GitHubRepository } from '../../types/api';

const List = styled.ul`
  list-style: none;
  margin: 0;
  padding: 0;
  max-height: 220px;
  overflow: auto;
  border: 1px solid ${({ theme }) => theme.colors.border};
  border-radius: ${({ theme }) => theme.radii.sm};
`;

const Option = styled.li<{ $selected: boolean }>`
  button {
    width: 100%;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    padding: 7px 10px;
    border: none;
    text-align: left;
    font-size: 13px;
    cursor: pointer;
    color: ${({ theme }) => theme.colors.text};
    background: ${({ $selected, theme }) => ($selected ? theme.colors.primaryMuted : 'transparent')};
    &:hover { background: ${({ theme }) => theme.colors.surfaceRaised}; }
  }
`;

const Private = styled.span`
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 11px;
  color: ${({ theme }) => theme.colors.textMuted};
`;

const InstallLink = styled.a`
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 12px;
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

  if (repos.isPending) return <Muted>Carregando repositórios do GitHub…</Muted>;
  if (repos.error && isGitHubAuthorizationRequired(repos.error)) {
    const here = `${window.location.pathname}${window.location.search}`;
    return (
      <Row>
        <Muted>Para listar seus repositórios, reautorize o GitHub.</Muted>
        <Button as="a" href={githubLoginUrl(here)}>
          Reautorize o GitHub
        </Button>
      </Row>
    );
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
        <Input
          aria-label="Buscar repositório"
          placeholder="Buscar por nome"
          value={filter}
          onChange={(event) => setFilter(event.target.value)}
          style={{ flex: 1, width: 'auto' }}
        />
        <Button type="button" title="Atualizar lista" aria-label="Atualizar lista" onClick={() => void repos.refetch()}>
          <RefreshCw size={14} aria-hidden />
        </Button>
      </Row>
      {visible.length === 0 ? (
        <Muted>Nenhum repositório encontrado.</Muted>
      ) : (
        <List role="listbox" aria-label="Repositórios">
          {visible.map((repo) => (
            <Option key={repo.full_name} $selected={value?.full_name === repo.full_name}>
              <button
                type="button"
                role="option"
                aria-selected={value?.full_name === repo.full_name}
                onClick={() => onChange(repo)}
              >
                {repo.full_name}
                {repo.private && (
                  <Private>
                    <Lock size={11} aria-hidden /> privado
                  </Private>
                )}
              </button>
            </Option>
          ))}
        </List>
      )}
      {repos.data.truncated && <Muted>Mostrando os primeiros 1.000 repositórios. Use a busca.</Muted>}
      <InstallLink href={repos.data.install_url} target="_blank" rel="noreferrer">
        Não encontrou? Instale ou configure o app no GitHub <ExternalLink size={12} aria-hidden />
      </InstallLink>
    </>
  );
}

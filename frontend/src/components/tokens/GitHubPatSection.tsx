import { useState, type FormEvent } from 'react';
import {
  Badge,
  Button,
  ConfirmDialog,
  DescriptionList,
  ErrorText,
  Input,
  Label,
  LoadingState,
  Muted,
  Panel,
  Row,
  SectionHeader,
  Stack,
} from '../../components/ui';
import { useDeleteGitHubPat, useGitHubPat, useSaveGitHubPat } from '../../hooks/useGitHubPat';
import { errorMessage } from '../../services/api';
import type { GitHubPatType } from '../../types/api';
import { formatDate } from './TokenList';

const TOKEN_MAX = 500;

const TYPE_LABELS: Record<GitHubPatType, string> = {
  classic: 'Classic',
  'fine-grained': 'Fine-grained',
};

/** The user's personal GitHub token: status plus a write-only form to save, replace or remove it (D2). */
export function GitHubPatSection({ id }: { id?: string }) {
  const status = useGitHubPat();
  const save = useSaveGitHubPat();
  const remove = useDeleteGitHubPat();
  const [token, setToken] = useState('');
  const [confirming, setConfirming] = useState(false);
  const configured = status.data?.configured ?? false;
  const trimmed = token.trim();

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (!trimmed) return;
    save.mutate(trimmed, { onSuccess: () => setToken('') });
  };

  return (
    <Panel id={id} $gap={2}>
      <SectionHeader
        title="Token pessoal do GitHub"
        description="Use um Personal Access Token da sua conta para criar repositórios nela. O valor fica criptografado e nunca é exibido depois de salvo."
      />
      {status.isPending && <LoadingState label="Carregando token pessoal…" />}
      {status.error && <ErrorText role="alert">{errorMessage(status.error)}</ErrorText>}
      {status.data && (
        <>
          {configured ? (
            <>
              <Row $gap={2}>
                <Badge $tone="success" $dot>
                  Configurado
                </Badge>
                <Muted>
                  {status.data.token_type ? TYPE_LABELS[status.data.token_type] : 'Tipo desconhecido'}
                </Muted>
              </Row>
              <DescriptionList $layout="grid">
                <div>
                  <dt>Conta do GitHub</dt>
                  <dd>{status.data.github_login ?? '—'}</dd>
                </div>
                <div>
                  <dt>Escopos</dt>
                  <dd>{status.data.scopes.length > 0 ? status.data.scopes.join(', ') : 'Nenhum escopo declarado'}</dd>
                </div>
                <div>
                  <dt>Atualizado em</dt>
                  <dd>{status.data.updated_at ? formatDate(status.data.updated_at) : '—'}</dd>
                </div>
              </DescriptionList>
            </>
          ) : (
            <Row $gap={2}>
              <Badge $tone="neutral" $dot>
                Não configurado
              </Badge>
              <Muted>Crie repositórios na sua conta pessoal cadastrando um token abaixo.</Muted>
            </Row>
          )}
          <Stack as="form" $gap={2} onSubmit={submit}>
            <Label>
              {configured ? 'Novo token pessoal do GitHub' : 'Token pessoal do GitHub'}
              <Input
                type="password"
                name="github-pat"
                value={token}
                maxLength={TOKEN_MAX}
                autoComplete="new-password"
                spellCheck={false}
                onChange={(event) => setToken(event.target.value)}
                placeholder={configured ? 'Cole o novo token para substituir' : 'ghp_… ou github_pat_…'}
              />
            </Label>
            <Muted>
              <strong>Classic</strong>: precisa dos escopos <code>repo</code> e <code>delete_repo</code> — o
              segundo permite remover automaticamente um repositório criado por uma tentativa que falhou.{' '}
              <strong>Fine-grained</strong>: conceda a permissão <em>Administration</em> (Read and write) aos
              repositórios desejados. O valor não é exibido depois de salvo.
            </Muted>
            {save.error && <ErrorText role="alert">{errorMessage(save.error)}</ErrorText>}
            <Row $justify="flex-end">
              {configured && (
                <Button type="button" $variant="danger" onClick={() => setConfirming(true)}>
                  Remover token
                </Button>
              )}
              <Button type="submit" $variant="primary" disabled={!trimmed || save.isPending}>
                {configured ? 'Substituir token' : 'Salvar token'}
              </Button>
            </Row>
          </Stack>
        </>
      )}
      {confirming && (
        <ConfirmDialog
          title="Remover token pessoal do GitHub"
          message="A criação de repositórios na sua conta pessoal deixa de funcionar até você cadastrar outro token."
          confirmLabel="Remover"
          danger
          pending={remove.isPending}
          error={remove.error ? errorMessage(remove.error) : null}
          onConfirm={() =>
            remove.mutate(undefined, {
              onSuccess: () => {
                setToken('');
                setConfirming(false);
              },
            })
          }
          onCancel={() => setConfirming(false)}
        />
      )}
    </Panel>
  );
}

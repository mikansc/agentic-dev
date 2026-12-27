import { ExternalLink, KeyRound } from 'lucide-react';
import { errorCode, errorField, errorMessage } from '../../services/api';
import { GitHubReauthorize } from '../auth/GitHubReauthorize';
import { repositoryErrorMessage } from '../projects/repositoryErrors';
import { IconLink, Muted, Notice, Stack, Text } from '../ui';
import type { TemplateDestination } from './DestinationSelector';
import { GITHUB_PAT_PATH } from './OwnerSelector';

interface ErrorInfo {
  title: string;
  message: string;
  /** Offers the link to /settings/tokens#github-pat. */
  pat?: boolean;
  /** Offers the installation link, from the error or the owners payload. */
  install?: boolean;
  /** Offers "Reautorize o GitHub". */
  reauthorize?: boolean;
}

const ERROR_INFO: Record<string, ErrorInfo> = {
  github_pat_required: {
    title: 'Token pessoal do GitHub necessário',
    message: 'Cadastre um token pessoal do GitHub para criar repositórios na sua conta.',
    pat: true,
  },
  github_pat_invalid: {
    title: 'Token pessoal do GitHub inválido',
    message:
      'O token é inválido, pertence a outra conta ou não tem o escopo necessário. Atualize-o e tente de novo.',
    pat: true,
  },
  github_pat_permission_missing: {
    title: 'Permissão do token pessoal insuficiente',
    message:
      'O token pessoal não tem permissão para criar repositórios ou gravar arquivos. Use um token classic com o escopo repo, ou um token fine-grained com Administration e Contents de leitura e escrita, e atualize-o. Para a remoção automática de um repositório cuja criação não foi concluída, o token classic também precisa do escopo delete_repo.',
    pat: true,
  },
  github_app_permission_missing: {
    title: 'Permissão do GitHub App ausente',
    message:
      'A instalação do app não tem permissão para criar repositórios. Atualize as permissões no GitHub e aprove a instalação.',
    install: true,
  },
  github_authorization_required: {
    title: 'Reautorize o GitHub',
    message: 'Sua autorização do GitHub expirou ou foi revogada.',
    reauthorize: true,
  },
  repo_access_denied: {
    title: 'Repositório fora do alcance do GitHub App',
    message: 'O app não vê este repositório. Instale ou atualize o app para vinculá-lo.',
    install: true,
  },
  github_unavailable: {
    title: 'GitHub indisponível',
    message: 'Não foi possível falar com o GitHub agora. Tente de novo em instantes.',
  },
  duplicate_alias: {
    title: 'Rótulo já em uso',
    message: 'Já existe um vínculo ativo com este rótulo. Escolha outro rótulo.',
  },
  duplicate_repository: {
    title: 'Repositório já vinculado',
    message: 'Este repositório já está vinculado ao projeto. Edite o vínculo existente ou escolha outro.',
  },
  not_found: {
    title: 'Projeto não encontrado',
    message: 'O projeto de destino não existe mais ou foi removido.',
  },
};

interface Props {
  error: unknown;
  /** Fallback installation URL of the owners payload, used when the error does not carry one. */
  ownersInstallUrl: string;
  destination?: TemplateDestination;
}

/** Actionable error of the creation flow: PAT, installation permission or GitHub authorization (RF-08). */
export function CreationError({ error, ownersInstallUrl, destination = 'new' }: Props) {
  const code = errorCode(error) ?? '';
  const info = ERROR_INFO[code];
  const installUrl = errorField<string>(error, 'install_url') ?? (info?.install ? ownersInstallUrl : undefined);
  const backendMessage = errorMessage(error);
  const preferBackendDetail = code === 'duplicate_alias' || code === 'duplicate_repository';
  const message = preferBackendDetail
    ? repositoryErrorMessage(error)
    : (info?.message ?? (backendMessage || ''));
  // The compensation failed: the repository stays on GitHub, so the user must be told (N2).
  const leftover = errorField<{ detail?: string }>(error, 'repository_leftover');

  return (
    <Notice $tone="danger" role="alert">
      <Stack $gap={2}>
        <Text as="strong" $size="base" $weight={600}>
          {info?.title ??
            (destination === 'existing'
              ? 'Não foi possível criar e vincular o repositório'
              : 'Não foi possível criar o projeto')}
        </Text>
        <Muted>{message}</Muted>
        {leftover?.detail && <Muted>{leftover.detail}</Muted>}
        {info?.pat && (
          <IconLink to={GITHUB_PAT_PATH}>
            <KeyRound size={12} aria-hidden /> Configurar token pessoal
          </IconLink>
        )}
        {installUrl && (
          <IconLink href={installUrl}>
            Revisar acesso do app <ExternalLink size={12} aria-hidden />
          </IconLink>
        )}
        {info?.reauthorize && <GitHubReauthorize message="Reautorize o GitHub para continuar." />}
      </Stack>
    </Notice>
  );
}

import { Building2, ExternalLink, User } from 'lucide-react';
import type { GitHubOwnerList } from '../../types/api';
import { TOKENS_PATH } from '../../routes/paths';
import { Badge, ChoiceCard, Fieldset, IconLink, Muted, Row, Stack, Text } from '../ui';
import { GitHubReauthorize } from '../auth/GitHubReauthorize';

/** Where the user configures the personal GitHub PAT (D6). */
export const GITHUB_PAT_PATH = `${TOKENS_PATH}#github-pat`;

function repositorySelectionText(selection: string | null): string {
  if (selection === 'all') return 'Todos os repositórios';
  if (selection === 'selected') return 'Repositórios selecionados';
  return 'Seleção de repositórios desconhecida';
}

interface Props {
  owners: GitHubOwnerList;
  /** null = the personal account; otherwise the organization login (D13). */
  value: string | null;
  onChange: (owner: string | null) => void;
}

/** Unified owner selector: personal account with PAT status plus the organizations of the App (D3, D13). */
export function OwnerSelector({ owners, value, onChange }: Props) {
  return (
    <Fieldset>
      <legend>Dono do repositório</legend>
      {owners.github_authorization_required && (
        <GitHubReauthorize message="Reautorize o GitHub para listar as organizações com o app instalado." />
      )}
      <Stack $gap={2}>
        <Stack $gap={1}>
          <ChoiceCard
            type="button"
            role="radio"
            aria-checked={value === null}
            $selected={value === null}
            onClick={() => onChange(null)}
          >
            <Row $gap={2}>
              <User size={14} aria-hidden />
              <Text as="strong" $size="base" $weight={600}>
                @{owners.personal.login}
              </Text>
              <Badge $tone={owners.personal.pat_configured ? 'success' : 'warning'} $size="sm">
                {owners.personal.pat_configured ? 'PAT configurado' : 'PAT não configurado'}
              </Badge>
            </Row>
            <Muted>Conta pessoal</Muted>
          </ChoiceCard>
          <IconLink to={GITHUB_PAT_PATH} $tone="muted">
            Configurar token pessoal do GitHub <ExternalLink size={12} aria-hidden />
          </IconLink>
        </Stack>
        {owners.organizations.map((organization) => {
          const selected = value === organization.login;
          const blocked = organization.can_create_repositories === false;
          const unknown = organization.can_create_repositories === null;
          return (
            <Stack $gap={1} key={organization.login}>
              <ChoiceCard
                type="button"
                role="radio"
                aria-checked={selected}
                $selected={selected}
                $disabled={blocked}
                disabled={blocked}
                onClick={() => onChange(organization.login)}
              >
                <Row $gap={2}>
                  <Building2 size={14} aria-hidden />
                  <Text as="strong" $size="base" $weight={600}>
                    @{organization.login}
                  </Text>
                  {blocked && (
                    <Badge $tone="warning" $size="sm">
                      Sem permissão de criação
                    </Badge>
                  )}
                  {unknown && (
                    <Badge $tone="warning" $size="sm">
                      Permissão de criação desconhecida
                    </Badge>
                  )}
                </Row>
                <Muted>
                  Organização · {repositorySelectionText(organization.repository_selection)}
                </Muted>
              </ChoiceCard>
              {blocked && (
                <Muted>
                  O app está instalado nesta organização, mas sem permissão para criar repositórios. Atualize as
                  permissões da instalação no GitHub.
                </Muted>
              )}
              {unknown && (
                <Muted>
                  O GitHub não informou as permissões desta instalação. A criação pode falhar; confira a instalação do
                  app.
                </Muted>
              )}
            </Stack>
          );
        })}
        {owners.organizations.length === 0 && (
          <Muted>Nenhuma organização com o app instalado.</Muted>
        )}
      </Stack>
      <IconLink href={owners.install_url} $tone="muted">
        Instalar o app em uma organização <ExternalLink size={12} aria-hidden />
      </IconLink>
    </Fieldset>
  );
}

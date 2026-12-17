import { useId } from 'react';
import { Building2, ExternalLink, User } from 'lucide-react';
import type { GitHubOwnerList } from '../../types/api';
import { TOKENS_PATH } from '../../routes/paths';
import { useRovingTabIndex } from '../../hooks/useRovingTabIndex';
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
  const legendId = useId();
  const hintsId = useId();
  // Index 0 is the personal account; the organizations follow in display order.
  const selectedIndex = value === null ? 0 : owners.organizations.findIndex((owner) => owner.login === value) + 1;
  const isDisabled = (index: number) =>
    index > 0 && owners.organizations[index - 1]?.can_create_repositories === false;
  const roving = useRovingTabIndex({
    count: owners.organizations.length + 1,
    selectedIndex,
    isDisabled,
    onSelect: (index) => onChange(index === 0 ? null : (owners.organizations[index - 1]?.login ?? null)),
  });

  return (
    <Fieldset>
      <legend id={legendId}>Dono do repositório</legend>
      {owners.github_authorization_required && (
        <GitHubReauthorize message="Reautorize o GitHub para listar as organizações com o app instalado." />
      )}
      <Stack $gap={2}>
        <Stack $gap={1} role="radiogroup" aria-labelledby={legendId}>
          <ChoiceCard
            ref={roving.setItemRef(0)}
            type="button"
            role="radio"
            aria-checked={value === null}
            tabIndex={roving.getTabIndex(0)}
            $selected={value === null}
            onClick={() => onChange(null)}
            onKeyDown={(event) => roving.handleKeyDown(event, 0)}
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
          {owners.organizations.map((organization, organizationIndex) => {
            const index = organizationIndex + 1;
            const selected = value === organization.login;
            const blocked = organization.can_create_repositories === false;
            const unknown = organization.can_create_repositories === null;
            return (
              <ChoiceCard
                key={organization.login}
                ref={roving.setItemRef(index)}
                type="button"
                role="radio"
                aria-checked={selected}
                aria-describedby={blocked || unknown ? `${hintsId}-${organizationIndex}` : undefined}
                tabIndex={roving.getTabIndex(index)}
                $selected={selected}
                $disabled={blocked}
                disabled={blocked}
                onClick={() => onChange(organization.login)}
                onKeyDown={(event) => roving.handleKeyDown(event, index)}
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
            );
          })}
        </Stack>
        <IconLink to={GITHUB_PAT_PATH} $tone="muted">
          Configurar token pessoal do GitHub <ExternalLink size={12} aria-hidden />
        </IconLink>
        {owners.organizations.map((organization, organizationIndex) => {
          const blocked = organization.can_create_repositories === false;
          const unknown = organization.can_create_repositories === null;
          if (!blocked && !unknown) return null;
          return (
            <Muted key={organization.login} id={`${hintsId}-${organizationIndex}`}>
              {blocked
                ? 'O app está instalado nesta organização, mas sem permissão para criar repositórios. Atualize as permissões da instalação no GitHub.'
                : 'O GitHub não informou as permissões desta instalação. A criação pode falhar; confira a instalação do app.'}
            </Muted>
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

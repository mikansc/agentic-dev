import type { GitHubRepoOptions } from '../../types/api';
import { Button, ErrorText, FormGrid, Input, Label, Muted, Row, Select, Stack, TextArea } from '../ui';
import type { TemplateDestination } from './DestinationSelector';

interface Props {
  destination?: TemplateDestination;
  repoName: string;
  projectName: string;
  alias?: string;
  description: string;
  gitignore: string;
  license: string;
  repoNameError?: string;
  aliasError?: string;
  options: GitHubRepoOptions | undefined;
  optionsError: boolean;
  optionsRefetching: boolean;
  onRetryOptions: () => void;
  onRepoNameChange: (value: string) => void;
  onProjectNameChange: (value: string) => void;
  onAliasChange?: (value: string) => void;
  onDescriptionChange: (value: string) => void;
  onGitignoreChange: (value: string) => void;
  onLicenseChange: (value: string) => void;
}

/** Repository identity and the optional `.gitignore`/license catalogs of GitHub (RF-02, RF-06). */
export function RepositoryFields({
  destination = 'new',
  repoName,
  projectName,
  alias = '',
  description,
  gitignore,
  license,
  repoNameError,
  aliasError,
  options,
  optionsError,
  optionsRefetching,
  onRetryOptions,
  onRepoNameChange,
  onProjectNameChange,
  onAliasChange,
  onDescriptionChange,
  onGitignoreChange,
  onLicenseChange,
}: Props) {
  return (
    <Stack $gap={3}>
      <FormGrid>
        <Stack $gap={1}>
          <Label htmlFor="template-repo-name">Nome do repositório *</Label>
          <Input
            id="template-repo-name"
            value={repoName}
            aria-required="true"
            autoComplete="off"
            spellCheck={false}
            onChange={(event) => onRepoNameChange(event.target.value)}
          />
          {repoNameError ? (
            <ErrorText role="alert">{repoNameError}</ErrorText>
          ) : (
            <Muted>Letras, números, ponto, hífen e sublinhado.</Muted>
          )}
        </Stack>
        {destination === 'existing' ? (
          <Stack $gap={1}>
            <Label htmlFor="template-repo-alias">Rótulo</Label>
            <Input
              id="template-repo-alias"
              value={alias}
              maxLength={200}
              autoComplete="off"
              placeholder="ex.: api"
              onChange={(event) => onAliasChange?.(event.target.value)}
            />
            {aliasError ? (
              <ErrorText role="alert">{aliasError}</ErrorText>
            ) : (
              <Muted>Nome curto para identificar o repositório no projeto. Em branco, usa owner/repo.</Muted>
            )}
          </Stack>
        ) : (
          <Label htmlFor="template-project-name">
            Nome do projeto
            <Input
              id="template-project-name"
              value={projectName}
              autoComplete="off"
              placeholder="Igual ao repositório"
              onChange={(event) => onProjectNameChange(event.target.value)}
            />
          </Label>
        )}
      </FormGrid>
      <Label htmlFor="template-description">
        Descrição
        <TextArea
          id="template-description"
          $mono={false}
          rows={3}
          value={description}
          onChange={(event) => onDescriptionChange(event.target.value)}
        />
      </Label>
      <FormGrid>
        <Label htmlFor="template-gitignore">
          .gitignore
          <Select
            id="template-gitignore"
            value={gitignore}
            disabled={!options}
            onChange={(event) => onGitignoreChange(event.target.value)}
          >
            <option value="">Nenhum</option>
            {(options?.gitignore_templates ?? []).map((template) => (
              <option key={template} value={template}>
                {template}
              </option>
            ))}
          </Select>
        </Label>
        <Label htmlFor="template-license">
          Licença
          <Select
            id="template-license"
            value={license}
            disabled={!options}
            onChange={(event) => onLicenseChange(event.target.value)}
          >
            <option value="">Nenhuma</option>
            {(options?.licenses ?? []).map((option) => (
              <option key={option.key} value={option.key}>
                {option.name}
              </option>
            ))}
          </Select>
        </Label>
      </FormGrid>
      {optionsError && (
        <Row>
          <Muted>Não foi possível carregar as opções do GitHub. Você pode criar o repositório sem elas.</Muted>
          <Button
            type="button"
            aria-label="Tentar de novo — recarregar opções do GitHub"
            disabled={optionsRefetching}
            onClick={onRetryOptions}
          >
            Tentar de novo
          </Button>
        </Row>
      )}
      {options?.source === 'fallback' && (
        <Muted>O GitHub não respondeu; a lista de opções veio do catálogo de reserva.</Muted>
      )}
    </Stack>
  );
}

import { ExternalLink } from 'lucide-react';
import type { ProjectFromTemplateResult, ProvisioningWarning } from '../../types/api';
import { BulletList, Button, IconLink, InlineCode, Muted, Notice, Row, Stack, Text } from '../ui';

/** Actionable text for each warning; the backend detail wins when it sent one (RF-09). */
export function warningMessage(warning: ProvisioningWarning): string {
  if (warning.detail.trim()) return warning.detail;
  switch (warning.code) {
    case 'github_app_access_missing':
      return 'O GitHub App não tem acesso ao repositório criado. Instale ou atualize o app para o projeto funcionar.';
    case 'template_files_commit_failed':
      return 'O repositório foi criado, mas os arquivos do template não foram enviados.';
    case 'branch_rename_failed':
      return 'A branch inicial do repositório não pôde ser renomeada.';
    default:
      return warning.code;
  }
}

interface Props {
  result: ProjectFromTemplateResult;
  onOpenProject: () => void;
}

/** Post-creation banner: partial failures stay visible until the user opens the new project (D17). */
export function CreationWarnings({ result, onOpenProject }: Props) {
  return (
    <Notice $tone="warning" role="status" aria-label="Avisos da criação">
      <Stack $gap={2}>
        <Text as="strong" $size="base" $weight={600}>
          Projeto criado com avisos
        </Text>
        <Muted>
          O repositório <InlineCode>{result.repository.full_name}</InlineCode> e o projeto{' '}
          <strong>{result.project.name}</strong> foram criados.
        </Muted>
        <BulletList $gap={1}>
          {result.warnings.map((warning) => (
            <li key={warning.code}>
              {warningMessage(warning)}
              {warning.install_url && (
                <>
                  {' '}
                  <IconLink href={warning.install_url}>
                    Revisar acesso do app <ExternalLink size={12} aria-hidden />
                  </IconLink>
                </>
              )}
            </li>
          ))}
        </BulletList>
        <Row $justify="flex-end">
          <Button type="button" $variant="primary" onClick={onOpenProject}>
            Abrir projeto
          </Button>
        </Row>
      </Stack>
    </Notice>
  );
}

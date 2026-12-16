import { useState } from 'react';
import { OwnerSelector } from '../components/templates/OwnerSelector';
import { defaultTemplate, TemplateCatalog } from '../components/templates/TemplateCatalog';
import {
  ErrorText,
  LoadingState,
  Notice,
  PageHeader,
  Panel,
  SectionHeader,
  Stack,
  Tabs,
} from '../components/ui';
import { useDocumentTitle } from '../hooks/useDocumentTitle';
import { useGitHubOwners } from '../hooks/useGitHubOwners';
import { useRepoTemplates } from '../hooks/useRepoTemplates';
import { TEMPLATES_LABEL } from '../routes/paths';
import { errorMessage } from '../services/api';

/** Id of the page's shared tab panel (D6). */
export const TEMPLATES_PANEL_ID = 'templates';

/** `/templates`: the repository template catalog with its two tabs (D6). */
export function TemplatesPage() {
  useDocumentTitle(TEMPLATES_LABEL);
  const templates = useRepoTemplates();
  const owners = useGitHubOwners();
  const [selectedTemplateId, setSelectedTemplateId] = useState<string | null>(null);
  const [owner, setOwner] = useState<string | null>(null);
  // Until the user picks one, the blank template is the default (D12); no effect is needed for that.
  const selectedTemplate =
    templates.data?.find((template) => template.id === selectedTemplateId) ??
    (templates.data ? defaultTemplate(templates.data) : undefined);

  return (
    <>
      <PageHeader
        title={TEMPLATES_LABEL}
        description="Crie um repositório e o projeto correspondente a partir de um template do catálogo."
      />
      <Tabs
        label="Templates"
        panelId={TEMPLATES_PANEL_ID}
        tabs={[
          {
            id: 'create',
            label: 'Criar projeto',
            content: (
              <Panel $gap={4}>
                <Stack $gap={2}>
                  <SectionHeader
                    title="Template"
                    description="O template define os arquivos iniciais do repositório e os campos do projeto."
                  />
                  {templates.isPending && <LoadingState label="Carregando templates…" />}
                  {templates.error && <ErrorText role="alert">{errorMessage(templates.error)}</ErrorText>}
                  {templates.data && (
                    <TemplateCatalog
                      templates={templates.data}
                      selectedId={selectedTemplate?.id ?? null}
                      onSelect={setSelectedTemplateId}
                    />
                  )}
                </Stack>
                <Stack $gap={2}>
                  {owners.isPending && <LoadingState label="Carregando donos do GitHub…" />}
                  {owners.error && <ErrorText role="alert">{errorMessage(owners.error)}</ErrorText>}
                  {owners.data && (
                    <OwnerSelector owners={owners.data} value={owner} onChange={setOwner} />
                  )}
                </Stack>
              </Panel>
            ),
          },
          {
            id: 'manage',
            label: 'Gerenciar templates',
            content: (
              <Panel $gap={2}>
                <SectionHeader title="Gerenciar templates" />
                <Notice $tone="info" role="status">
                  A criação, edição e remoção de templates do catálogo será disponibilizada em seguida.
                </Notice>
              </Panel>
            ),
          },
        ]}
      />
    </>
  );
}

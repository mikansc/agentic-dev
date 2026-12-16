import { TemplateCreateForm } from '../components/templates/TemplateCreateForm';
import { TemplateManage } from '../components/templates/TemplateManage';
import { ErrorText, LoadingState, PageHeader, Panel, Tabs } from '../components/ui';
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
                {templates.isPending && <LoadingState label="Carregando templates…" />}
                {templates.error && <ErrorText role="alert">{errorMessage(templates.error)}</ErrorText>}
                {owners.isPending && <LoadingState label="Carregando donos do GitHub…" />}
                {owners.error && <ErrorText role="alert">{errorMessage(owners.error)}</ErrorText>}
                {templates.data && owners.data && (
                  <TemplateCreateForm templates={templates.data} owners={owners.data} />
                )}
              </Panel>
            ),
          },
          {
            id: 'manage',
            label: 'Gerenciar templates',
            content: (
              <Panel $gap={4}>
                {templates.isPending && <LoadingState label="Carregando templates…" />}
                {templates.error && <ErrorText role="alert">{errorMessage(templates.error)}</ErrorText>}
                {templates.data && <TemplateManage templates={templates.data} />}
              </Panel>
            ),
          },
        ]}
      />
    </>
  );
}

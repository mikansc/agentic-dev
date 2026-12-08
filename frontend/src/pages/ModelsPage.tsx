import { ModelCatalog } from '../components/settings/ModelCatalog';
import { ErrorText, Muted, PageHeader } from '../components/ui';
import { useDocumentTitle } from '../hooks/useDocumentTitle';
import { useModels } from '../hooks/useModels';
import { MODELS_LABEL } from '../routes/paths';
import { errorMessage } from '../services/api';

export function ModelsPage() {
  useDocumentTitle(MODELS_LABEL);
  const models = useModels();
  return (
    <>
      <PageHeader
        title={MODELS_LABEL}
        description="Os modelos do catálogo valem para toda a instância e ficam disponíveis aos agentes de todos os projetos."
      />
      {models.isPending && <Muted>Carregando…</Muted>}
      {models.error && <ErrorText role="alert">{errorMessage(models.error)}</ErrorText>}
      {models.data && <ModelCatalog models={models.data} />}
    </>
  );
}

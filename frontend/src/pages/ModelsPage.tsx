import styled from 'styled-components';
import { ModelCatalog } from '../components/settings/ModelCatalog';
import { useDocumentTitle } from '../hooks/useDocumentTitle';
import { useModels } from '../hooks/useModels';
import { MODELS_LABEL } from '../routes/paths';
import { errorMessage } from '../services/api';
import { ErrorText, Muted } from '../styles/ui';

const Header = styled.header`
  display: flex;
  flex-direction: column;
  gap: 4px;
  h1 { margin: 0; font-size: 20px; }
`;

export function ModelsPage() {
  useDocumentTitle(MODELS_LABEL);
  const models = useModels();
  return (
    <>
      <Header>
        <h1>{MODELS_LABEL}</h1>
        <Muted>Os modelos do catálogo valem para toda a instância e ficam disponíveis aos agentes de todos os projetos.</Muted>
      </Header>
      {models.isPending && <Muted>Carregando…</Muted>}
      {models.error && <ErrorText role="alert">{errorMessage(models.error)}</ErrorText>}
      {models.data && <ModelCatalog models={models.data} />}
    </>
  );
}

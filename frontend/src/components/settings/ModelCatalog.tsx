import { useMutation } from '@tanstack/react-query';
import { FlaskConical, Pencil, Plus, Trash2 } from 'lucide-react';
import { Fragment, useState } from 'react';
import styled from 'styled-components';
import { useHarnesses } from '../../hooks/useModels';
import { usePermissions } from '../../hooks/usePermissions';
import { api, errorMessage } from '../../services/api';
import { Button, ErrorText, Muted, Row } from '../../styles/ui';
import type { CatalogModel, StructuredOutputTestResult } from '../../types/api';
import { ModelDeleteDialog } from './ModelDeleteDialog';
import { ModelFormDialog } from './ModelFormDialog';
import { formatPrice, formatStructuredOutputProbe, harnessLabel, supportsStructuredOutput } from './modelRules';

const Table = styled.table`
  width: 100%;
  border-collapse: collapse;
  font-size: 13px;
  th, td {
    text-align: left;
    padding: 8px 10px;
    border-bottom: 1px solid ${({ theme }) => theme.colors.border};
    vertical-align: middle;
  }
  th { color: ${({ theme }) => theme.colors.textMuted}; font-weight: 500; font-size: 12px; }
  code { font-family: ${({ theme }) => theme.font.mono}; font-size: 12px; }
`;

const ProbeSuccess = styled.p`
  margin: 0;
  font-size: 12px;
  color: ${({ theme }) => theme.colors.success};
`;

/** "3.5 / 15" (USD per million tokens, input / output), or a dash for a model without prices. */
function priceLabel(model: CatalogModel): string {
  if (model.input_price_per_mtok === null || model.output_price_per_mtok === null) return '—';
  return `${formatPrice(model.input_price_per_mtok)} / ${formatPrice(model.output_price_per_mtok)}`;
}

interface ProbeState {
  modelId: string;
  result?: StructuredOutputTestResult;
  error?: string;
}

/** The catalog as a table, read-only without `settings.manage`. */
export function ModelCatalog({ models }: { models: CatalogModel[] }) {
  const canEdit = usePermissions().can('settings.manage');
  const harnesses = useHarnesses().data;
  const [editing, setEditing] = useState<CatalogModel | 'new' | null>(null);
  const [deleting, setDeleting] = useState<CatalogModel | null>(null);
  const [probe, setProbe] = useState<ProbeState | null>(null);

  const testProbe = useMutation({
    mutationFn: (modelId: string) => api.testStructuredOutput(modelId),
    onMutate: (modelId) => {
      setProbe({ modelId });
    },
    onSuccess: (result, modelId) => {
      setProbe({ modelId, result });
    },
    onError: (error, modelId) => {
      setProbe({ modelId, error: errorMessage(error) });
    },
  });

  const colSpan = canEdit ? 8 : 7;

  return (
    <>
      {canEdit ? (
        <Row $justify="flex-end">
          <Button type="button" $variant="primary" onClick={() => setEditing('new')}>
            <Plus size={14} /> Novo modelo
          </Button>
        </Row>
      ) : (
        <Muted>Somente administradores podem alterar o catálogo de modelos.</Muted>
      )}
      {models.length === 0 ? (
        <Muted>
          {canEdit
            ? 'Nenhum modelo cadastrado. Cadastre o primeiro modelo para disponibilizá-lo aos agentes de todos os projetos.'
            : 'Nenhum modelo cadastrado. Um administrador precisa cadastrar o primeiro modelo.'}
        </Muted>
      ) : (
        <Table>
          <thead>
            <tr>
              <th>Título</th>
              <th>Identificador</th>
              <th>Harness</th>
              <th>Extração</th>
              <th>Perfil</th>
              <th>Preço entrada / saída (USD por 1M)</th>
              <th>Agentes</th>
              {canEdit && <th aria-label="Ações" />}
            </tr>
          </thead>
          <tbody>
            {models.map((model) => {
              const rowProbe = probe?.modelId === model.id ? probe : null;
              const isTestingThis = testProbe.isPending && probe?.modelId === model.id;
              return (
                <Fragment key={model.id}>
                  <tr>
                    <td>{model.title}</td>
                    <td>
                      <code>{model.identifier}</code>
                    </td>
                    <td>{harnessLabel(model.harness, harnesses)}</td>
                    <td>{model.instructor_mode ?? 'auto'}</td>
                    <td>{model.provider_profile_name ?? '—'}</td>
                    <td>{priceLabel(model)}</td>
                    <td>{model.usage_count}</td>
                    {canEdit && (
                      <td>
                        <Row>
                          {supportsStructuredOutput(model.harness, harnesses) && model.provider_profile_id !== null && (
                            <Button
                              type="button"
                              disabled={testProbe.isPending}
                              onClick={() => testProbe.mutate(model.id)}
                              aria-label={`Testar ${model.title}`}
                            >
                              <FlaskConical size={14} /> Testar
                            </Button>
                          )}
                          <Button type="button" onClick={() => setEditing(model)} aria-label={`Editar ${model.title}`}>
                            <Pencil size={14} /> Editar
                          </Button>
                          <Button
                            type="button"
                            $variant="danger"
                            onClick={() => setDeleting(model)}
                            aria-label={`Excluir ${model.title}`}
                          >
                            <Trash2 size={14} /> Excluir
                          </Button>
                        </Row>
                      </td>
                    )}
                  </tr>
                  {rowProbe && (
                    <tr>
                      <td colSpan={colSpan}>
                        {isTestingThis && <Muted role="status">Testando extração estruturada em "{model.title}"…</Muted>}
                        {!isTestingThis && rowProbe.result?.ok && (
                          <ProbeSuccess role="status">{formatStructuredOutputProbe(rowProbe.result)}</ProbeSuccess>
                        )}
                        {!isTestingThis && rowProbe.result && !rowProbe.result.ok && (
                          <ErrorText role="alert">{formatStructuredOutputProbe(rowProbe.result)}</ErrorText>
                        )}
                        {!isTestingThis && rowProbe.error && (
                          <ErrorText role="alert">✖ {rowProbe.error}</ErrorText>
                        )}
                      </td>
                    </tr>
                  )}
                </Fragment>
              );
            })}
          </tbody>
        </Table>
      )}
      {editing && <ModelFormDialog model={editing === 'new' ? null : editing} onClose={() => setEditing(null)} />}
      {deleting && <ModelDeleteDialog model={deleting} onClose={() => setDeleting(null)} />}
    </>
  );
}

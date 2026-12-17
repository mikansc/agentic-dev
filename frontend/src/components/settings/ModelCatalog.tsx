import { useMutation } from '@tanstack/react-query';
import { FlaskConical, Pencil, Plus, Trash2 } from 'lucide-react';
import { Fragment, useEffect, useMemo, useState } from 'react';
import { useHarnesses } from '../../hooks/useModels';
import { usePermissions } from '../../hooks/usePermissions';
import { api, errorMessage } from '../../services/api';
import type { CatalogModel, StructuredOutputTestResult } from '../../types/api';
import {
  Button,
  InlineCode,
  Muted,
  Notice,
  Panel,
  Row,
  SearchInput,
  SectionHeader,
  Table,
  TableContainer,
  Td,
  Th,
} from '../ui';
import { ModelDeleteDialog } from './ModelDeleteDialog';
import { ModelFormDialog } from './ModelFormDialog';
import { filterModelsByTitle } from './modelSearch';
import {
  formatEfforts,
  formatPrice,
  formatStructuredOutputProbe,
  harnessLabel,
  supportsStructuredOutput,
} from './modelRules';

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
  const [query, setQuery] = useState('');
  const filtered = useMemo(() => filterModelsByTitle(models, query), [models, query]);

  // The field is hidden while the catalog is empty; keeping the old term would hide the next model that appears.
  useEffect(() => {
    if (models.length === 0) setQuery('');
  }, [models.length]);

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

  const colSpan = canEdit ? 9 : 8;

  return (
    <Panel $gap={3}>
      <SectionHeader
        title="Catálogo de modelos"
        description="Título, identificador, harness e consumo de cada modelo disponível aos agentes."
        actions={
          canEdit ? (
            <Button type="button" $variant="primary" onClick={() => setEditing('new')}>
              <Plus size={14} /> Novo modelo
            </Button>
          ) : undefined
        }
      />
      {!canEdit && <Muted>Somente administradores podem alterar o catálogo de modelos.</Muted>}
      {models.length > 0 && (
        <SearchInput
          aria-label="Buscar modelos"
          placeholder="Buscar por título…"
          value={query}
          onValueChange={setQuery}
        />
      )}
      {models.length === 0 ? (
        <Muted>
          {canEdit
            ? 'Nenhum modelo cadastrado. Cadastre o primeiro modelo para disponibilizá-lo aos agentes de todos os projetos.'
            : 'Nenhum modelo cadastrado. Um administrador precisa cadastrar o primeiro modelo.'}
        </Muted>
      ) : filtered.length === 0 ? (
        <Muted role="status">Nenhum modelo encontrado para "{query.trim()}"</Muted>
      ) : (
        <TableContainer>
          <Table>
            <thead>
              <tr>
                <Th>Título</Th>
                <Th>Identificador</Th>
                <Th>Harness</Th>
                <Th>Extração</Th>
                <Th>Esforços</Th>
                <Th>Perfil</Th>
                <Th>Preço entrada / saída (USD por 1M)</Th>
                <Th>Agentes</Th>
                {canEdit && <Th aria-label="Ações" />}
              </tr>
            </thead>
            <tbody>
              {filtered.map((model) => {
                const rowProbe = probe?.modelId === model.id ? probe : null;
                const isTestingThis = testProbe.isPending && probe?.modelId === model.id;
                return (
                  <Fragment key={model.id}>
                    <tr>
                      <Td>{model.title}</Td>
                      <Td>
                        <InlineCode>{model.identifier}</InlineCode>
                      </Td>
                      <Td>{harnessLabel(model.harness, harnesses)}</Td>
                      <Td>{model.instructor_mode ?? 'auto'}</Td>
                      <Td>{formatEfforts(model.available_efforts, model.harness, harnesses)}</Td>
                      <Td>{model.provider_profile_name ?? '—'}</Td>
                      <Td>{priceLabel(model)}</Td>
                      <Td>{model.usage_count}</Td>
                      {canEdit && (
                        <Td>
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
                        </Td>
                      )}
                    </tr>
                    {rowProbe && (
                      <tr>
                        <Td colSpan={colSpan}>
                          {isTestingThis && <Muted role="status">Testando extração estruturada em "{model.title}"…</Muted>}
                          {!isTestingThis && rowProbe.result?.ok && (
                            <Notice $tone="success" role="status">
                              {formatStructuredOutputProbe(rowProbe.result)}
                            </Notice>
                          )}
                          {!isTestingThis && rowProbe.result && !rowProbe.result.ok && (
                            <Notice $tone="danger" role="alert">
                              {formatStructuredOutputProbe(rowProbe.result)}
                            </Notice>
                          )}
                          {!isTestingThis && rowProbe.error && (
                            <Notice $tone="danger" role="alert">
                              ✖ {rowProbe.error}
                            </Notice>
                          )}
                        </Td>
                      </tr>
                    )}
                  </Fragment>
                );
              })}
            </tbody>
          </Table>
        </TableContainer>
      )}
      {editing && (
        <ModelFormDialog
          model={editing === 'new' ? null : editing}
          onClose={() => setEditing(null)}
          onSaved={() => setQuery('')}
        />
      )}
      {deleting && <ModelDeleteDialog model={deleting} onClose={() => setDeleting(null)} />}
    </Panel>
  );
}

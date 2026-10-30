import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Minus, Pencil, Plus } from 'lucide-react';
import { useState } from 'react';
import styled from 'styled-components';
import { queryKeys } from '../../hooks/useWebSocket';
import { api, errorCode, errorMessage } from '../../services/api';
import { Button, ErrorText, Input, Label, Muted, Row, TextArea } from '../../styles/ui';
import type { CardHandoff as Handoff, HandoffContent, TaskCard } from '../../types/api';

type ListField = 'decisions' | 'pending' | 'risks';

export const SECTIONS: { field: ListField; title: string }[] = [
  { field: 'decisions', title: 'Decisões' },
  { field: 'pending', title: 'Pendências' },
  { field: 'risks', title: 'Riscos' },
];

export const RUNNING_CONFLICT = 'O card está em execução; tente quando terminar.';
export const EMPTY_NO_PRODUCERS = 'Nenhuma coluna deste quadro produz handoff.';
export const EMPTY_NO_HANDOFF = 'Nenhum handoff ainda.';

const EMPTY: HandoffContent = { summary: '', decisions: [], pending: [], risks: [] };

const Box = styled.div`
  display: flex;
  flex-direction: column;
  gap: 10px;
`;

const Section = styled.section`
  h4 {
    margin: 0 0 4px;
    font-size: 13px;
  }
  p,
  ul {
    margin: 0;
    white-space: pre-wrap;
  }
  ul {
    padding-left: 18px;
  }
`;

const Raw = styled.pre`
  margin: 0;
  padding: 8px;
  overflow: auto;
  max-height: 320px;
  border-radius: ${({ theme }) => theme.radii.sm};
  background: ${({ theme }) => theme.colors.bg};
  font-family: ${({ theme }) => theme.font.mono};
  font-size: 12px;
`;

const Chip = styled.span`
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 12px;
  background: ${({ theme }) => theme.colors.primaryMuted};
`;

const Select = styled.select`
  padding: 4px 8px;
  border-radius: ${({ theme }) => theme.radii.sm};
  border: 1px solid ${({ theme }) => theme.colors.border};
  background: ${({ theme }) => theme.colors.bg};
  color: inherit;
`;

/** Who and when, e.g. "v3 · humano · Ana · 30/10 14:02". */
export function versionLabel(handoff: Pick<Handoff, 'version' | 'origin' | 'created_at'> & Partial<Handoff>): string {
  const when = new Date(handoff.created_at).toLocaleString('pt-BR', {
    day: '2-digit',
    month: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  });
  const author = handoff.edited_by ? handoff.edited_by.name || handoff.edited_by.github_login : null;
  return [`v${handoff.version}`, handoff.origin === 'agent' ? 'agente' : 'humano', author, when]
    .filter(Boolean)
    .join(' · ');
}

function Formatted({ content }: { content: HandoffContent }) {
  return (
    <Box>
      <Section>
        <h4>Resumo</h4>
        <p>{content.summary}</p>
      </Section>
      {SECTIONS.map(({ field, title }) => (
        <Section key={field}>
          <h4>{title}</h4>
          {content[field].length === 0 ? (
            <Muted>Nenhum</Muted>
          ) : (
            <ul>
              {content[field].map((item, i) => (
                <li key={i}>{item}</li>
              ))}
            </ul>
          )}
        </Section>
      ))}
    </Box>
  );
}

/** Field-by-field form of a handoff; validates what the server would refuse (blank summary or items). */
function HandoffForm({
  initial,
  columns,
  onCancel,
  onSave,
}: {
  initial: HandoffContent;
  /** Columns to choose from when creating a handoff; omitted when editing one column. */
  columns?: { key: string; name: string }[];
  onCancel: () => void;
  onSave: (columnKey: string | null, content: HandoffContent) => Promise<void>;
}) {
  const [content, setContent] = useState<HandoffContent>(initial);
  const [column, setColumn] = useState(columns?.[0]?.key ?? null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const setItem = (field: ListField, index: number, value: string) =>
    setContent((c) => ({ ...c, [field]: c[field].map((item, i) => (i === index ? value : item)) }));

  const submit = async () => {
    const cleaned: HandoffContent = {
      summary: content.summary.trim(),
      decisions: content.decisions.map((s) => s.trim()),
      pending: content.pending.map((s) => s.trim()),
      risks: content.risks.map((s) => s.trim()),
    };
    if (!cleaned.summary) return setError('O resumo não pode ficar vazio.');
    if (SECTIONS.some(({ field }) => cleaned[field].some((item) => !item))) {
      return setError('Remova os itens vazios antes de salvar.');
    }
    setSaving(true);
    setError(null);
    try {
      await onSave(column, cleaned);
    } catch (e) {
      setError(errorCode(e) === 'card_running' ? RUNNING_CONFLICT : errorMessage(e));
    } finally {
      setSaving(false);
    }
  };

  return (
    <Box as="form" aria-label="Editar handoff" onSubmit={(e) => (e.preventDefault(), void submit())}>
      {columns && (
        <Label>
          Coluna
          <Select aria-label="Coluna do handoff" value={column ?? ''} onChange={(e) => setColumn(e.target.value)}>
            {columns.map((c) => (
              <option key={c.key} value={c.key}>
                {c.name}
              </option>
            ))}
          </Select>
        </Label>
      )}
      <Label>
        Resumo
        <TextArea
          aria-label="Resumo"
          rows={4}
          value={content.summary}
          onChange={(e) => setContent((c) => ({ ...c, summary: e.target.value }))}
        />
      </Label>
      {SECTIONS.map(({ field, title }) => (
        <Label key={field} as="div">
          {title}
          {content[field].map((item, i) => (
            <Row key={i}>
              <Input aria-label={`${title} ${i + 1}`} value={item} onChange={(e) => setItem(field, i, e.target.value)} />
              <Button
                type="button"
                $variant="ghost"
                aria-label={`Remover de ${title}`}
                onClick={() => setContent((c) => ({ ...c, [field]: c[field].filter((_, j) => j !== i) }))}
              >
                <Minus size={14} />
              </Button>
            </Row>
          ))}
          <div>
            <Button
              type="button"
              $variant="ghost"
              onClick={() => setContent((c) => ({ ...c, [field]: [...c[field], ''] }))}
            >
              <Plus size={14} /> Adicionar em {title}
            </Button>
          </div>
        </Label>
      ))}
      {error && <ErrorText role="alert">{error}</ErrorText>}
      <Row $justify="flex-end">
        <Button type="button" $variant="ghost" onClick={onCancel}>
          Cancelar
        </Button>
        <Button type="submit" $variant="primary" disabled={saving}>
          Salvar
        </Button>
      </Row>
    </Box>
  );
}

/**
 * The "Handoff" tab of a card (feature 027, contracts/ui.md): newest version of each column, formatted or
 * as JSON, older versions read-only, and a form that saves a new human version while the card is idle.
 */
export function CardHandoff({ card }: { card: TaskCard }) {
  const queryClient = useQueryClient();
  const handoffs = useQuery({ queryKey: queryKeys.cardHandoffs(card.id), queryFn: () => api.getCardHandoffs(card.id) });
  const [selected, setSelected] = useState<string | null>(null);
  const [raw, setRaw] = useState(false);
  const [older, setOlder] = useState<Handoff | null>(null);
  const [showVersions, setShowVersions] = useState(false);
  const [mode, setMode] = useState<'view' | 'edit' | 'create'>('view');

  if (handoffs.isLoading) return <Muted>Carregando handoff…</Muted>;
  if (handoffs.error) return <ErrorText>{errorMessage(handoffs.error)}</ErrorText>;
  const data = handoffs.data ?? { producers: [], columns: [] };
  const editable = !card.is_archived && card.status !== 'running';
  const missing = data.producers.filter((p) => !data.columns.some((c) => c.column_key === p.key));
  const column = data.columns.find((c) => c.column_key === selected) ?? data.columns[0];

  const save = async (columnKey: string, content: HandoffContent) => {
    await api.createCardHandoff(card.id, columnKey, content);
    setMode('view');
    setOlder(null);
    setSelected(columnKey);
    await queryClient.invalidateQueries({ queryKey: queryKeys.cardHandoffs(card.id) });
  };

  if (mode === 'create') {
    return (
      <HandoffForm
        initial={EMPTY}
        columns={missing}
        onCancel={() => setMode('view')}
        onSave={(key, content) => save(key!, content)}
      />
    );
  }

  const createButton = editable && missing.length > 0 && (
    <Button type="button" onClick={() => setMode('create')}>
      <Plus size={14} /> Criar handoff
    </Button>
  );

  if (!column) {
    return (
      <Row $justify="space-between">
        <Muted>{data.producers.length === 0 ? EMPTY_NO_PRODUCERS : EMPTY_NO_HANDOFF}</Muted>
        {createButton}
      </Row>
    );
  }

  if (mode === 'edit') {
    return (
      <HandoffForm
        initial={column.latest.content}
        onCancel={() => setMode('view')}
        onSave={(_, content) => save(column.column_key, content)}
      />
    );
  }

  const shown = older ?? column.latest;
  const openVersion = async (version: number) => {
    setOlder(version === column.latest.version ? null : await api.getCardHandoffVersion(card.id, column.column_key, version));
  };

  return (
    <Box data-testid="card-handoff">
      <Row $justify="space-between">
        <Row>
          <Select
            aria-label="Coluna de origem"
            value={column.column_key}
            onChange={(e) => (setSelected(e.target.value), setOlder(null))}
          >
            {data.columns.map((c) => (
              <option key={c.column_key} value={c.column_key}>
                {c.column_name}
              </option>
            ))}
          </Select>
          <Chip>{versionLabel(shown)}</Chip>
        </Row>
        <Row>
          <Button type="button" $variant="ghost" aria-pressed={raw} onClick={() => setRaw((r) => !r)}>
            {raw ? 'Formatado' : 'JSON'}
          </Button>
          {editable && !older && (
            <Button type="button" onClick={() => setMode('edit')}>
              <Pencil size={14} /> Editar
            </Button>
          )}
          {createButton}
        </Row>
      </Row>
      {older && (
        <Row>
          <Muted role="status">Versão antiga (somente leitura).</Muted>
          <Button type="button" $variant="ghost" onClick={() => setOlder(null)}>
            Voltar à atual
          </Button>
        </Row>
      )}
      {raw ? <Raw data-testid="handoff-json">{JSON.stringify(shown.content, null, 2)}</Raw> : <Formatted content={shown.content} />}
      <div>
        <Button type="button" $variant="ghost" aria-expanded={showVersions} onClick={() => setShowVersions((v) => !v)}>
          Versões ({column.versions.length})
        </Button>
        {showVersions && (
          <ul aria-label="Versões do handoff">
            {column.versions.map((v) => (
              <li key={v.version}>
                <Button type="button" $variant="ghost" onClick={() => void openVersion(v.version)}>
                  {versionLabel(v)}
                </Button>
              </li>
            ))}
          </ul>
        )}
      </div>
    </Box>
  );
}

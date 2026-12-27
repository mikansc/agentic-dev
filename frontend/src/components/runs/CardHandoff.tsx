import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Minus, Pencil, Plus } from 'lucide-react';
import { useState } from 'react';
import styled from 'styled-components';
import { queryKeys } from '../../hooks/useWebSocket';
import { api, errorCode, errorMessage } from '../../services/api';
import type { CardHandoff as Handoff, HandoffContent, TaskCard } from '../../types/api';
import {
  Badge,
  BulletList,
  Button,
  CodeBlock,
  DividedSection,
  ErrorText,
  Input,
  Label,
  Muted,
  Notice,
  Row,
  Select,
  Stack,
  Text,
  TextArea,
} from '../ui';
import { HandoffReferences } from './HandoffReferences';

type ListField = 'decisions' | 'pending' | 'risks';

const PreBulletList = styled(BulletList)`
  white-space: pre-wrap;
`;

export const SECTIONS: { field: ListField; title: string }[] = [
  { field: 'decisions', title: 'Decisões' },
  { field: 'pending', title: 'Pendências' },
  { field: 'risks', title: 'Riscos' },
];

export const RUNNING_CONFLICT = 'O card está em execução; tente quando terminar.';
export const EMPTY_NO_PRODUCERS = 'Nenhuma coluna deste quadro produz handoff.';
export const EMPTY_NO_HANDOFF = 'Nenhum handoff ainda.';
export const REFS_KEPT = 'As referências desta versão serão mantidas na nova versão; só os textos são editáveis.';

const EMPTY: HandoffContent = { summary: '', decisions: [], pending: [], risks: [] };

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
    <Stack $gap={2}>
      <DividedSection $gap={1}>
        <Text as="h4" $size="md" $weight={600}>
          Resumo
        </Text>
        <Text as="p" $whiteSpace="pre-wrap">
          {content.summary}
        </Text>
      </DividedSection>
      {SECTIONS.map(({ field, title }) => (
        <DividedSection key={field} $gap={1}>
          <Text as="h4" $size="md" $weight={600}>
            {title}
          </Text>
          {content[field].length === 0 ? (
            <Muted>Nenhum</Muted>
          ) : (
            <PreBulletList $gap={1}>
              {content[field].map((item, i) => (
                <li key={i}>{item}</li>
              ))}
            </PreBulletList>
          )}
        </DividedSection>
      ))}
    </Stack>
  );
}

/** Field-by-field form of a handoff; validates what the server would refuse (blank summary or items). */
function HandoffForm({
  initial,
  columns,
  refsKept = false,
  onCancel,
  onSave,
}: {
  initial: HandoffContent;
  /** Columns to choose from when creating a handoff; omitted when editing one column. */
  columns?: { key: string; name: string }[];
  /** The version being edited has references: the new one keeps them (D7). */
  refsKept?: boolean;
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
    <Stack as="form" $gap={2} aria-label="Editar handoff" onSubmit={(e) => (e.preventDefault(), void submit())}>
      {refsKept && <Notice $tone="info" role="status">{REFS_KEPT}</Notice>}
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
    </Stack>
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
  if (handoffs.error) return <ErrorText role="alert">{errorMessage(handoffs.error)}</ErrorText>;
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
        refsKept={column.latest.refs != null}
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
    <Stack $gap={2} data-testid="card-handoff">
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
          <Badge $tone="primary">{versionLabel(shown)}</Badge>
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
        <Notice
          $tone="info"
          role="status"
          action={
            <Button type="button" $variant="ghost" onClick={() => setOlder(null)}>
              Voltar à atual
            </Button>
          }
        >
          Versão antiga (somente leitura).
        </Notice>
      )}
      {raw ? (
        <CodeBlock data-testid="handoff-json" $maxHeight={320} $wrap>
          {JSON.stringify(shown.refs ? { content: shown.content, refs: shown.refs } : shown.content, null, 2)}
        </CodeBlock>
      ) : (
        <Formatted content={shown.content} />
      )}
      <HandoffReferences key={`${column.column_key}:${shown.version}`} refs={shown.refs} />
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
    </Stack>
  );
}

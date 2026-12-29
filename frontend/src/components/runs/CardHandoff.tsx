import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Minus, Pencil, Plus } from 'lucide-react';
import { useState } from 'react';
import styled from 'styled-components';
import { queryKeys } from '../../hooks/useWebSocket';
import { api, errorCode, errorMessage } from '../../services/api';
import { contextLimits } from '../agents/contextLimits';
import type {
  CardHandoff as Handoff,
  CardHandoffAgent,
  HandoffContent,
  HandoffEditableExtra,
  HandoffProducer,
  TaskCard,
} from '../../types/api';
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
export const OVER_LIMIT = 'Reduza os textos acima do limite antes de salvar; nada é cortado.';
export const EMPTY_NO_HANDOFF = 'Nenhum handoff ainda.';
export const REFS_KEPT = 'As referências desta versão serão mantidas na nova versão; só os textos são editáveis.';

/** The card is not stopped: a job runs or is about to (the server answers 409). */
const BUSY_STATUSES: TaskCard['status'][] = ['running', 'queued', 'waiting_slot', 'waiting_clone'];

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
      {Object.entries(content.extras ?? {}).map(([key, text]) => (
        <DividedSection key={key} $gap={1}>
          <Text as="h4" $size="md" $weight={600}>
            {key}
          </Text>
          <Text as="p" $whiteSpace="pre-wrap">
            {text}
          </Text>
        </DividedSection>
      ))}
    </Stack>
  );
}

/** Characters as the server counts them (code points, not UTF-16 units). */
export const charCount = (text: string): number => Array.from(text).length;

/** Producers with no version yet: where "Criar handoff" can start. */
export function missingProducers(producers: HandoffProducer[], agents: CardHandoffAgent[]): HandoffProducer[] {
  return producers.filter((p) =>
    p.agent_id ? !agents.some((a) => a.agent_id === p.agent_id) : !agents.some((a) => a.key === `column:${p.key}`),
  );
}

const agentLabel = (agent: Pick<CardHandoffAgent, 'agent_name' | 'column_name'>) =>
  [agent.agent_name ?? 'Sem agente', agent.column_name].join(' · ');

/** Field-by-field form of a handoff; validates what the server would refuse (blank summary or items). */
function HandoffForm({
  initial,
  producers,
  extras = [],
  refsKept = false,
  onCancel,
  onSave,
}: {
  initial: HandoffContent;
  /** Producers to choose from when creating a handoff; omitted when editing an agent's. */
  producers?: HandoffProducer[];
  /** Extras the edit may fill, with their ceilings; new ones are not created here. */
  extras?: HandoffEditableExtra[];
  /** The version being edited has references: the new one keeps them (D7). */
  refsKept?: boolean;
  onCancel: () => void;
  onSave: (producer: HandoffProducer | null, content: HandoffContent) => Promise<void>;
}) {
  const [content, setContent] = useState<HandoffContent>(initial);
  const [producerIndex, setProducerIndex] = useState(0);
  const [extraTexts, setExtraTexts] = useState<Record<string, string>>(
    Object.fromEntries(extras.map((e) => [e.key, initial.extras?.[e.key] ?? ''])),
  );
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const setItem = (field: ListField, index: number, value: string) =>
    setContent((c) => ({ ...c, [field]: c[field].map((item, i) => (i === index ? value : item)) }));

  const lengths = extras.map((e) => ({ extra: e, length: charCount(extraTexts[e.key] ?? '') }));
  const total = lengths.reduce((sum, l) => sum + l.length, 0);
  const overLimit = lengths.some((l) => l.length > l.extra.max_chars) || total > contextLimits.extrasTotalMaxChars;

  const submit = async () => {
    const cleaned: HandoffContent = {
      summary: content.summary.trim(),
      decisions: content.decisions.map((s) => s.trim()),
      pending: content.pending.map((s) => s.trim()),
      risks: content.risks.map((s) => s.trim()),
    };
    const filled = extras.filter((e) => (extraTexts[e.key] ?? '').trim());
    if (filled.length > 0) cleaned.extras = Object.fromEntries(filled.map((e) => [e.key, (extraTexts[e.key] ?? '').trim()]));
    if (!cleaned.summary) return setError('O resumo não pode ficar vazio.');
    if (SECTIONS.some(({ field }) => cleaned[field].some((item) => !item))) {
      return setError('Remova os itens vazios antes de salvar.');
    }
    setSaving(true);
    setError(null);
    try {
      await onSave(producers?.[producerIndex] ?? null, cleaned);
    } catch (e) {
      setError(errorCode(e) === 'card_running' ? RUNNING_CONFLICT : errorMessage(e));
    } finally {
      setSaving(false);
    }
  };

  return (
    <Stack as="form" $gap={2} aria-label="Editar handoff" onSubmit={(e) => (e.preventDefault(), void submit())}>
      {refsKept && <Notice $tone="info" role="status">{REFS_KEPT}</Notice>}
      {producers && (
        <Label>
          Agente
          <Select
            aria-label="Agente do handoff"
            value={producerIndex}
            onChange={(e) => setProducerIndex(Number(e.target.value))}
          >
            {producers.map((p, i) => (
              <option key={`${p.key}:${p.agent_id ?? ''}`} value={i}>
                {[p.agent_name ?? 'Sem agente', p.name].join(' · ')}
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
      {lengths.map(({ extra, length }) => (
        <Label key={extra.key}>
          {extra.key}
          <TextArea
            aria-label={`Extra ${extra.key}`}
            rows={4}
            value={extraTexts[extra.key] ?? ''}
            onChange={(e) => setExtraTexts((t) => ({ ...t, [extra.key]: e.target.value }))}
          />
          {length > extra.max_chars ? (
            <ErrorText data-testid={`counter-${extra.key}`}>
              {length} / {extra.max_chars}
            </ErrorText>
          ) : (
            <Muted data-testid={`counter-${extra.key}`}>
              {length} / {extra.max_chars}
            </Muted>
          )}
        </Label>
      ))}
      {extras.length > 0 &&
        (total > contextLimits.extrasTotalMaxChars ? (
          <ErrorText data-testid="counter-total">
            Total dos extras: {total} / {contextLimits.extrasTotalMaxChars}
          </ErrorText>
        ) : (
          <Muted data-testid="counter-total">
            Total dos extras: {total} / {contextLimits.extrasTotalMaxChars}
          </Muted>
        ))}
      {overLimit && <ErrorText role="alert">{OVER_LIMIT}</ErrorText>}
      {error && <ErrorText role="alert">{error}</ErrorText>}
      <Row $justify="flex-end">
        <Button type="button" $variant="ghost" onClick={onCancel}>
          Cancelar
        </Button>
        <Button type="submit" $variant="primary" disabled={saving || overLimit}>
          Salvar
        </Button>
      </Row>
    </Stack>
  );
}

/**
 * The "Handoff" tab of a card (epic 04edd5a0, D13): one entry per producing agent with its newest version, standard
 * fields and extras, formatted or as JSON, older versions read-only, and a form that saves a new human version of
 * that agent while the card is stopped. Limits come from `contracts/context-limits.json`; nothing is cut.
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
  const data = handoffs.data ?? { producers: [], agents: [] };
  const editable = !card.is_archived && !BUSY_STATUSES.includes(card.status);
  const missing = missingProducers(data.producers, data.agents);
  const group = data.agents.find((a) => a.key === selected) ?? data.agents[0];

  const afterSave = async (key: string | null) => {
    setMode('view');
    setOlder(null);
    setSelected(key);
    await queryClient.invalidateQueries({ queryKey: queryKeys.cardHandoffs(card.id) });
  };

  if (mode === 'create') {
    return (
      <HandoffForm
        initial={EMPTY}
        producers={missing}
        onCancel={() => setMode('view')}
        onSave={async (producer, content) => {
          await api.createCardHandoff(card.id, { agent_id: producer!.agent_id ?? null, column_key: producer!.key }, content);
          await afterSave(producer!.agent_id ?? `column:${producer!.key}`);
        }}
      />
    );
  }

  const createButton = editable && missing.length > 0 && (
    <Button type="button" onClick={() => setMode('create')}>
      <Plus size={14} /> Criar handoff
    </Button>
  );

  if (!group) {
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
        initial={group.latest.content}
        extras={group.editable_extras}
        refsKept={group.latest.refs != null}
        onCancel={() => setMode('view')}
        onSave={async (_, content) => {
          await api.createCardHandoff(card.id, { agent_id: group.agent_id, column_key: group.column_key }, content);
          await afterSave(group.key);
        }}
      />
    );
  }

  const shown = older ?? group.latest;
  const openVersion = async (seq: number) => {
    setOlder(seq === group.latest.seq ? null : await api.getCardHandoffVersion(card.id, seq));
  };

  return (
    <Stack $gap={2} data-testid="card-handoff">
      <Row $justify="space-between">
        <Row>
          <Select
            aria-label="Agente produtor"
            value={group.key}
            onChange={(e) => (setSelected(e.target.value), setOlder(null))}
          >
            {data.agents.map((a) => (
              <option key={a.key} value={a.key}>
                {agentLabel(a)}
              </option>
            ))}
          </Select>
          <Badge $tone="primary">{versionLabel(shown)}</Badge>
          {shown.agent_name && <Badge $tone="neutral">{shown.agent_name}</Badge>}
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
      {shown.warnings && shown.warnings.length > 0 && (
        <Notice $tone="warning" role="status" aria-label="Avisos da versão">
          <BulletList $gap={1}>
            {shown.warnings.map((w, i) => (
              <li key={`${w.code}:${i}`}>{w.detail || w.code}</li>
            ))}
          </BulletList>
        </Notice>
      )}
      {raw ? (
        <CodeBlock data-testid="handoff-json" $maxHeight={320} $wrap>
          {JSON.stringify(shown.refs ? { content: shown.content, refs: shown.refs } : shown.content, null, 2)}
        </CodeBlock>
      ) : (
        <Formatted content={shown.content} />
      )}
      <HandoffReferences key={`${group.key}:${shown.seq}`} refs={shown.refs} />
      <div>
        <Button type="button" $variant="ghost" aria-expanded={showVersions} onClick={() => setShowVersions((v) => !v)}>
          Versões ({group.versions.length})
        </Button>
        {showVersions && (
          <ul aria-label="Versões do handoff">
            {group.versions.map((v) => (
              <li key={v.seq}>
                <Button type="button" $variant="ghost" onClick={() => void openVersion(v.seq)}>
                  {versionLabel(v)}
                  {v.agent_name ? ` · ${v.agent_name}${v.agent_version ? ` v${v.agent_version}` : ''}` : ''}
                </Button>
              </li>
            ))}
          </ul>
        )}
      </div>
    </Stack>
  );
}

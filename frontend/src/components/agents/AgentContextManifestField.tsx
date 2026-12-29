import { Plus, Trash2 } from 'lucide-react';
import { useState } from 'react';
import type { ContextDefaultField, ContextExtra, ContextManifest } from '../../types/api';
import { Button, CheckboxField, ErrorText, Fieldset, FormGrid, Input, Label, Muted, Row, Stack } from '../ui';
import { contextLimits, EXTRA_DESCRIPTION_MAX, READ_EXTRAS_MAX } from './contextLimits';
import { DEFAULT_FIELDS, DEFAULT_FIELD_LABELS, newExtra, totalExtraChars } from './contextManifest';

interface Props {
  manifest: ContextManifest;
  /** Problems that block saving, as computed by `manifestErrors`. */
  errors: string[];
  onChange: (manifest: ContextManifest) => void;
}

function toggle(fields: ContextDefaultField[], field: ContextDefaultField, on: boolean): ContextDefaultField[] {
  return DEFAULT_FIELDS.filter((f) => (f === field ? on : fields.includes(f)));
}

const EMPTY_PRODUCE = { default_fields: [] as ContextDefaultField[], extras: [] as ContextExtra[] };

/** What the agent reads and delivers on Kanban cards (epic 04edd5a0, D1); limits come from contracts/context-limits.json. */
export function AgentContextManifestField({ manifest, errors, onChange }: Props) {
  const { read, produce } = manifest;
  const [subscribed, setSubscribed] = useState(read.extras.join(', '));
  const extras = produce?.extras ?? [];
  const total = totalExtraChars(extras);
  const setRead = (patch: Partial<ContextManifest['read']>) => onChange({ ...manifest, read: { ...read, ...patch } });
  const setProduce = (patch: Partial<typeof EMPTY_PRODUCE>) => {
    const next = { ...(produce ?? EMPTY_PRODUCE), ...patch };
    // No field and no extra means "delivers no handoff", stored as null (same as a new agent).
    onChange({ ...manifest, produce: next.default_fields.length === 0 && next.extras.length === 0 ? null : next });
  };
  const setExtra = (index: number, patch: Partial<ContextExtra>) =>
    setProduce({ extras: extras.map((extra, i) => (i === index ? { ...extra, ...patch } : extra)) });

  return (
    <Fieldset>
      <legend>Contexto do agente</legend>
      <Stack $gap={3}>
        <Stack $gap={1}>
          <strong>O que o agente lê</strong>
          <CheckboxField label="Card" checked={read.card} onChange={(e) => setRead({ card: e.target.checked })} />
          <CheckboxField label="Épico" checked={read.epic} onChange={(e) => setRead({ epic: e.target.checked })} />
          <CheckboxField label="Escopo" checked={read.scope} onChange={(e) => setRead({ scope: e.target.checked })} />
          <Muted>Campos padrão do handoff de todos os agentes que já entregaram no card:</Muted>
          {DEFAULT_FIELDS.map((field) => (
            <CheckboxField
              key={field}
              label={`Ler ${DEFAULT_FIELD_LABELS[field].toLowerCase()}`}
              checked={read.default_fields.includes(field)}
              onChange={(e) => setRead({ default_fields: toggle(read.default_fields, field, e.target.checked) })}
            />
          ))}
          <Label>
            Extras assinados (chaves separadas por vírgula)
            <Input
              value={subscribed}
              placeholder="plano_completo"
              onChange={(e) => {
                setSubscribed(e.target.value);
                setRead({ extras: e.target.value.split(',').map((k) => k.trim()).filter(Boolean) });
              }}
            />
          </Label>
          <Muted>
            {read.extras.length}/{READ_EXTRAS_MAX} extras assinados
          </Muted>
        </Stack>
        <Stack $gap={1}>
          <strong>O que o agente entrega</strong>
          <Muted>Sem nenhum campo marcado nem extra, o agente não entrega handoff.</Muted>
          {DEFAULT_FIELDS.map((field) => (
            <CheckboxField
              key={field}
              label={`Entregar ${DEFAULT_FIELD_LABELS[field].toLowerCase()}`}
              checked={produce?.default_fields.includes(field) ?? false}
              onChange={(e) => setProduce({ default_fields: toggle(produce?.default_fields ?? [], field, e.target.checked) })}
            />
          ))}
          <strong>Extras entregues</strong>
          {extras.map((extra, index) => (
            <FormGrid key={index}>
              <Label>
                Chave do extra {index + 1}
                <Input
                  value={extra.key}
                  maxLength={contextLimits.keyMaxLength}
                  onChange={(e) => setExtra(index, { key: e.target.value })}
                />
              </Label>
              <Label>
                Limite de caracteres do extra {index + 1}
                <Input
                  type="number"
                  min={contextLimits.maxCharsMin}
                  max={contextLimits.maxCharsMax}
                  value={extra.max_chars}
                  onChange={(e) => setExtra(index, { max_chars: Number(e.target.value) })}
                />
              </Label>
              <Label>
                Descrição do extra {index + 1}
                <Input
                  value={extra.description}
                  maxLength={EXTRA_DESCRIPTION_MAX}
                  onChange={(e) => setExtra(index, { description: e.target.value })}
                />
              </Label>
              <Row>
                <Muted>
                  {extra.description.length}/{EXTRA_DESCRIPTION_MAX}
                </Muted>
                <Button
                  type="button"
                  $variant="ghost"
                  aria-label={`Remover extra ${index + 1}`}
                  onClick={() => setProduce({ extras: extras.filter((_, i) => i !== index) })}
                >
                  <Trash2 size={14} />
                </Button>
              </Row>
            </FormGrid>
          ))}
          <Row>
            <Button
              type="button"
              disabled={extras.length >= contextLimits.maxCount}
              onClick={() => setProduce({ extras: [...extras, newExtra()] })}
            >
              <Plus size={14} /> Adicionar extra
            </Button>
            <Muted>
              {extras.length}/{contextLimits.maxCount} extras · {total}/{contextLimits.extrasTotalMaxChars} caracteres
            </Muted>
          </Row>
        </Stack>
        {errors.map((message) => (
          <ErrorText key={message} role="alert">
            {message}
          </ErrorText>
        ))}
      </Stack>
    </Fieldset>
  );
}

import { Globe, Pencil, Trash2 } from 'lucide-react';
import { useState, type FormEvent } from 'react';
import { useAgentTags, useCreateAgentTag, useDeleteAgentTag, useUpdateAgentTag } from '../../hooks/useAgentTags';
import { errorCode, errorField, errorMessage } from '../../services/api';
import { theme } from '../../styles/theme';
import type { AgentTag, AgentTagUsage } from '../../types/api';
import {
  AgentTagBadge,
  Button,
  ConfirmDialog,
  ErrorText,
  Input,
  InsetCard,
  Modal,
  Muted,
  Notice,
  PlainList,
  Row,
  Select,
  Stack,
  type AgentTagColor,
} from '../ui';

const TAG_NAME_MAX = 40;
const AUTO_COLOR = '';
const COLOR_KEYS = Object.keys(theme.colors.agentTag) as AgentTagColor[];

function plural(count: number, one: string, many: string): string {
  return `${count} ${count === 1 ? one : many}`;
}

/** `N agentes · M projetos`, the usage shown next to every tag. */
export function tagUsageLabel(usage: AgentTagUsage): string {
  return `${plural(usage.agent_count, 'agente', 'agentes')} · ${plural(usage.project_count, 'projeto', 'projetos')}`;
}

/** The message of a failed write; a name collision gets its own wording. */
function writeError(error: unknown): string {
  return errorCode(error) === 'tag_name_conflict' ? 'Já existe uma tag com este nome.' : errorMessage(error);
}

function ColorSelect({
  value,
  onChange,
  label,
  withAuto = false,
}: {
  value: string;
  onChange: (color: string) => void;
  label: string;
  withAuto?: boolean;
}) {
  return (
    <Select aria-label={label} value={value} onChange={(event) => onChange(event.target.value)}>
      {withAuto && <option value={AUTO_COLOR}>Automática</option>}
      {COLOR_KEYS.map((key) => (
        <option key={key} value={key}>
          {theme.colors.agentTag[key].label}
        </option>
      ))}
    </Select>
  );
}

function CreateTagForm() {
  const create = useCreateAgentTag();
  const [name, setName] = useState('');
  const [color, setColor] = useState(AUTO_COLOR);

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (!name.trim() || create.isPending) return;
    create.mutate(
      { name, ...(color ? { color: color as AgentTagColor } : {}) },
      {
        onSuccess: () => {
          setName('');
          setColor(AUTO_COLOR);
        },
      },
    );
  };

  return (
    <form onSubmit={submit} aria-label="Nova tag">
      <Stack $gap={2}>
        <Row $gap={2}>
          <Input
            aria-label="Nome da nova tag"
            placeholder="Nome da tag"
            maxLength={TAG_NAME_MAX}
            value={name}
            onChange={(event) => {
              setName(event.target.value);
              create.reset();
            }}
          />
          <ColorSelect label="Cor da nova tag" value={color} onChange={setColor} withAuto />
          <Button type="submit" $variant="primary" disabled={!name.trim() || create.isPending}>
            Criar tag
          </Button>
        </Row>
        {create.error && <ErrorText role="alert">{writeError(create.error)}</ErrorText>}
      </Stack>
    </form>
  );
}

function EditTagRow({ tag, onDone }: { tag: AgentTag; onDone: () => void }) {
  const update = useUpdateAgentTag();
  const [name, setName] = useState(tag.name);
  const [color, setColor] = useState<string>(tag.color);

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (!name.trim() || update.isPending) return;
    update.mutate({ id: tag.id, body: { name, color: color as AgentTagColor } }, { onSuccess: onDone });
  };

  return (
    <form onSubmit={submit} aria-label={`Editar tag ${tag.name}`}>
      <Stack $gap={2}>
        <Row $gap={2}>
          <Input
            aria-label={`Nome da tag ${tag.name}`}
            maxLength={TAG_NAME_MAX}
            value={name}
            autoFocus
            onChange={(event) => {
              setName(event.target.value);
              update.reset();
            }}
          />
          <ColorSelect label={`Cor da tag ${tag.name}`} value={color} onChange={setColor} />
          <Button type="submit" $variant="primary" disabled={!name.trim() || update.isPending}>
            Salvar
          </Button>
          <Button type="button" onClick={onDone}>
            Cancelar
          </Button>
        </Row>
        {update.error && <ErrorText role="alert">{writeError(update.error)}</ErrorText>}
      </Stack>
    </form>
  );
}

/** What the confirmation shows: the tag and the impact of unlinking it (from the list or from a concurrent 409). */
interface PendingDelete {
  tag: AgentTag;
  usage: AgentTagUsage;
}

function usageOf(source: Partial<AgentTagUsage> | undefined, fallback: AgentTagUsage): AgentTagUsage {
  return {
    agent_count: source?.agent_count ?? fallback.agent_count,
    global_agent_count: source?.global_agent_count ?? fallback.global_agent_count,
    project_count: source?.project_count ?? fallback.project_count,
  };
}

/**
 * Management of the global agent tag catalog (epic b88e5fc2, D1-D3, D7), open from Propriedades → Agentes.
 *
 * The catalog belongs to the whole instance, so the modal warns about the scope before any change. A tag without
 * agents is deleted at once; one in use asks for confirmation showing the agents and projects affected, which also
 * covers a tag another user linked after the list was loaded (409 `tag_in_use`).
 */
export function AgentTagsModal({ onClose }: { onClose: () => void }) {
  const tags = useAgentTags();
  const remove = useDeleteAgentTag();
  const [editing, setEditing] = useState<string | null>(null);
  const [pending, setPending] = useState<PendingDelete | null>(null);

  const requestDelete = (tag: AgentTag) => {
    const usage = usageOf(tag, tag);
    if (usage.agent_count > 0) {
      remove.reset();
      setPending({ tag, usage });
      return;
    }
    remove.mutate(
      { id: tag.id, confirm: false },
      {
        onError: (error) => {
          if (errorCode(error) === 'tag_in_use') {
            remove.reset();
            const impact = {
              agent_count: errorField<number>(error, 'agent_count'),
              global_agent_count: errorField<number>(error, 'global_agent_count'),
              project_count: errorField<number>(error, 'project_count'),
            };
            setPending({ tag, usage: usageOf(impact, usage) });
          }
        },
      },
    );
  };

  const confirmDelete = () => {
    if (!pending) return;
    remove.mutate({ id: pending.tag.id, confirm: true }, { onSuccess: () => setPending(null) });
  };

  const list = tags.data ?? [];

  return (
    <>
      <Modal title="Gerenciar tags" onClose={onClose} $size="md">
        <Stack $gap={3}>
          <Notice $tone="info" icon={<Globe size={14} />}>
            As tags são globais na instância: renomear, recolorir ou excluir uma tag vale para todos os projetos.
          </Notice>
          <CreateTagForm />
          {remove.error && !pending && <ErrorText role="alert">{errorMessage(remove.error)}</ErrorText>}
          {tags.isLoading ? (
            <Muted>Carregando tags…</Muted>
          ) : tags.error ? (
            <ErrorText role="alert">{errorMessage(tags.error)}</ErrorText>
          ) : list.length === 0 ? (
            <Muted>Nenhuma tag criada ainda.</Muted>
          ) : (
            <PlainList $gap={2}>
              {list.map((tag) => (
                <InsetCard as="li" key={tag.id} $radius="sm" data-testid={`tag-${tag.name}`}>
                  {editing === tag.id ? (
                    <EditTagRow tag={tag} onDone={() => setEditing(null)} />
                  ) : (
                    <Row $justify="space-between" $gap={3}>
                      <Row $gap={2}>
                        <AgentTagBadge $color={tag.color} $size="md">
                          {tag.name}
                        </AgentTagBadge>
                        <Muted>{tagUsageLabel(tag)}</Muted>
                      </Row>
                      <Row $gap={1} $wrap={false}>
                        <Button
                          $variant="ghost"
                          onClick={() => setEditing(tag.id)}
                          aria-label={`Editar tag ${tag.name}`}
                        >
                          <Pencil size={14} />
                        </Button>
                        <Button
                          $variant="ghost"
                          onClick={() => requestDelete(tag)}
                          disabled={remove.isPending}
                          aria-label={`Excluir tag ${tag.name}`}
                        >
                          <Trash2 size={14} />
                        </Button>
                      </Row>
                    </Row>
                  )}
                </InsetCard>
              ))}
            </PlainList>
          )}
        </Stack>
      </Modal>
      {pending && (
        <ConfirmDialog
          title="Excluir tag em uso"
          danger
          confirmLabel="Excluir e desvincular"
          message={
            <>
              A tag <strong>{pending.tag.name}</strong> está em {plural(pending.usage.agent_count, 'agente', 'agentes')} de{' '}
              {plural(pending.usage.project_count, 'projeto', 'projetos')}. Ao excluí-la, ela será removida desses agentes.
              Os agentes não são alterados.
            </>
          }
          pending={remove.isPending}
          error={remove.error ? errorMessage(remove.error) : null}
          onConfirm={confirmDelete}
          onCancel={() => {
            remove.reset();
            setPending(null);
          }}
        />
      )}
    </>
  );
}

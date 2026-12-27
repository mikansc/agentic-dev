import { Trash2 } from 'lucide-react';
import { useState, type FormEvent } from 'react';
import type { Idea, IdeaLink } from '../../types/api';
import { Button, ConfirmDialog, ErrorText, Input, Label, Muted, PlainList, Row, SmartLink, Stack, Text } from '../ui';
import { isHttpUrl } from './ideaState';
import { useIdeaLinks } from './useIdeaLinks';

interface Props {
  idea: Idea;
  /** Receives the idea the backend answered with, to put it in the cache. */
  onIdeaChange: (next: Idea) => void;
}

const ADDRESS_REQUIRED = 'Informe o endereço do link';
// The request caps of the backend (`IDEA_LINK_*_PAYLOAD_MAX`): above them it answers a generic 422 in English
// instead of `link_invalid` with its reason. They stay above the rules (2048, 120 and 300 characters, counted after
// stripping), so the backend still judges the length and says why.
const URL_PAYLOAD_MAX = 10_000;
const TEXT_PAYLOAD_MAX = 5_000;

const nameOf = (link: IdeaLink) => link.title ?? link.url;

/**
 * The reference links of an idea's context (D5): the address, the title and the description the people wrote.
 * The product never opens an address; each one is a link that opens in a new tab. While the idea is `awaiting`
 * it also offers to add and to remove (after a confirmation); afterwards it is only for reading.
 */
export function IdeaContextLinks({ idea, onIdeaChange }: Props) {
  const { links, limits } = idea.context;
  const awaiting = idea.status === 'awaiting';
  const actions = useIdeaLinks(idea, onIdeaChange);
  const [asked, setAsked] = useState<IdeaLink | null>(null);
  // The link the dialog is about may be gone by now (removed by someone else, or the idea left `awaiting`).
  const removing = awaiting ? (links.find((link) => link.id === asked?.id) ?? null) : null;

  return (
    <Stack $gap={2} as="section" aria-label="Links">
      <Text as="h4" $size="md" $weight={600}>
        Links
      </Text>
      {awaiting && (
        <Muted data-testid="links-usage">
          {limits.links.used} de {limits.links.max} links
        </Muted>
      )}
      {links.length > 0 ? (
        <PlainList $gap={2} aria-label="Links anexados">
          {links.map((link) => (
            <li key={link.id}>
              <Row $justify="space-between" $wrap={false} $align="flex-start">
                {isHttpUrl(link.url) ? (
                  <Text as={SmartLink} href={link.url} external $weight={600} $tone="primary" $overflowWrap="anywhere" $flex={1}>
                    {nameOf(link)}
                  </Text>
                ) : (
                  <Text $weight={600} $overflowWrap="anywhere" $flex={1}>
                    {nameOf(link)}
                  </Text>
                )}
                {awaiting && (
                  <Button
                    type="button"
                    $size="sm"
                    $variant="ghost"
                    aria-label={`Remover o link ${nameOf(link)}`}
                    onClick={() => {
                      actions.resetRemove();
                      setAsked(link);
                    }}
                  >
                    <Trash2 size={14} aria-hidden /> Remover
                  </Button>
                )}
              </Row>
              {link.title && <Muted $overflowWrap="anywhere">{link.url}</Muted>}
              {link.description && <Text $size="sm" $overflowWrap="anywhere">{link.description}</Text>}
              {link.created_by && <Muted>{link.created_by.github_login ?? link.created_by.email}</Muted>}
            </li>
          ))}
        </PlainList>
      ) : (
        <Muted>Nenhum link anexado ainda.</Muted>
      )}
      {awaiting && <AddLinkForm adding={actions.adding} error={actions.addError} onAdd={actions.add} onEdit={actions.resetAdd} />}
      {removing && (
        <ConfirmDialog
          title="Remover link"
          message={`Remover o link "${nameOf(removing)}" do contexto da ideia?`}
          confirmLabel="Remover"
          confirmIcon={<Trash2 size={14} aria-hidden />}
          danger
          pending={actions.removing}
          error={actions.removeError}
          onConfirm={() => actions.remove(removing.id, { onSuccess: () => setAsked(null) })}
          onCancel={() => setAsked(null)}
        />
      )}
    </Stack>
  );
}

interface FormProps {
  adding: boolean;
  /** The backend's reason for refusing the last link, as it came. */
  error: string | null;
  onAdd: (input: { url: string; title: string; description: string }, options: { onSuccess: () => void }) => void;
  /** Called when the person edits a field: the last refusal no longer applies. */
  onEdit: () => void;
}

function AddLinkForm({ adding, error, onAdd, onEdit }: FormProps) {
  const [url, setUrl] = useState('');
  const [title, setTitle] = useState('');
  const [description, setDescription] = useState('');
  const [blank, setBlank] = useState(false);

  const change = (set: (value: string) => void) => (event: { target: { value: string } }) => {
    set(event.target.value);
    setBlank(false);
    onEdit();
  };
  const submit = (event: FormEvent) => {
    event.preventDefault();
    // Only a blank address is stopped here: the backend judges everything else and says why (D18).
    if (url.trim() === '') {
      setBlank(true);
      return;
    }
    onAdd(
      { url, title, description },
      {
        onSuccess: () => {
          setUrl('');
          setTitle('');
          setDescription('');
        },
      },
    );
  };

  return (
    <form onSubmit={submit} noValidate aria-label="Adicionar link">
      <Stack $gap={2}>
        <Label>
          Endereço
          <Input
            value={url}
            onChange={change(setUrl)}
            inputMode="url"
            autoComplete="off"
            placeholder="https://"
            maxLength={URL_PAYLOAD_MAX}
            aria-invalid={blank || undefined}
          />
        </Label>
        <Label>
          Título (opcional)
          <Input value={title} onChange={change(setTitle)} autoComplete="off" maxLength={TEXT_PAYLOAD_MAX} />
        </Label>
        <Label>
          Descrição (opcional)
          <Input value={description} onChange={change(setDescription)} autoComplete="off" maxLength={TEXT_PAYLOAD_MAX} />
        </Label>
        {(blank || error) && <ErrorText role="alert">{blank ? ADDRESS_REQUIRED : error}</ErrorText>}
        <Row>
          <Button type="submit" disabled={adding}>
            {adding ? 'Adicionando…' : 'Adicionar link'}
          </Button>
        </Row>
      </Stack>
    </form>
  );
}

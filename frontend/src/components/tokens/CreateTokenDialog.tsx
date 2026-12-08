import { useState, type FormEvent } from 'react';
import { Button, ErrorText, Fieldset, Input, Label, Modal, Muted, Row, Select } from '../../components/ui';
import { useCreateToken } from '../../hooks/useTokens';
import { errorCode, errorMessage } from '../../services/api';
import type { PersonalTokenCreate, PersonalTokenIssued, TokenScope } from '../../types/api';
import { SCOPE_LABELS } from './TokenList';

export const MAX_NAME = 100;

const EXPIRY_OPTIONS: { value: string; label: string; days: PersonalTokenCreate['expires_in_days'] }[] = [
  { value: '30', label: '30 dias', days: 30 },
  { value: '90', label: '90 dias', days: 90 },
  { value: 'never', label: 'Sem expiração', days: null },
];

function createError(error: unknown): string {
  return errorCode(error) === 'conflict' ? 'Já existe um token ativo com este nome.' : errorMessage(error);
}

export function CreateTokenDialog({
  onClose,
  onCreated,
}: {
  onClose: () => void;
  onCreated: (token: PersonalTokenIssued) => void;
}) {
  const [name, setName] = useState('');
  // No default: the user must choose what the token may do (FR-018).
  const [scope, setScope] = useState<TokenScope | null>(null);
  const [expiry, setExpiry] = useState('30');
  const create = useCreateToken();
  const trimmed = name.trim();
  const valid = trimmed.length >= 1 && trimmed.length <= MAX_NAME && scope !== null;

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!valid) return;
    const days = EXPIRY_OPTIONS.find((o) => o.value === expiry)?.days;
    create.mutate({ name: trimmed, scope, expires_in_days: days === undefined ? 30 : days }, { onSuccess: onCreated });
  };

  return (
    <Modal title="Gerar token" onClose={onClose} $size="sm">
      <form onSubmit={submit} style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
        <Label>
          Nome
          <Input
            value={name}
            maxLength={MAX_NAME}
            onChange={(e) => setName(e.target.value)}
            placeholder="Claude Code - notebook"
            aria-invalid={create.error ? true : undefined}
            autoFocus
          />
        </Label>
        {create.error && <ErrorText role="alert">{createError(create.error)}</ErrorText>}
        <Fieldset>
          <legend>Escopo</legend>
          <Row $gap={3}>
            {(Object.keys(SCOPE_LABELS) as TokenScope[]).map((value) => (
              <label key={value}>
                <input
                  type="radio"
                  name="scope"
                  value={value}
                  checked={scope === value}
                  onChange={() => setScope(value)}
                />
                {SCOPE_LABELS[value]}
              </label>
            ))}
          </Row>
        </Fieldset>
        {scope === 'runner' && (
          <Muted>Um token de runner só conecta um runner local: ele não acessa a API nem o servidor MCP.</Muted>
        )}
        <Label>
          Validade
          <Select $fullWidth value={expiry} onChange={(e) => setExpiry(e.target.value)}>
            {EXPIRY_OPTIONS.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </Select>
        </Label>
        <Muted>O valor do token é exibido uma única vez, logo após gerar.</Muted>
        <Row $justify="flex-end">
          <Button type="button" onClick={onClose}>
            Cancelar
          </Button>
          <Button $variant="primary" type="submit" disabled={!valid || create.isPending}>
            Gerar
          </Button>
        </Row>
      </form>
    </Modal>
  );
}

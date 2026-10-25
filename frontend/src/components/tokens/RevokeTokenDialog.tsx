import { useRevokeToken } from '../../hooks/useTokens';
import { errorMessage } from '../../services/api';
import { Button, ErrorText, Muted, Row } from '../../styles/ui';
import type { PersonalToken } from '../../types/api';
import { Modal } from '../layout/Modal';

export function RevokeTokenDialog({ token, onClose }: { token: PersonalToken; onClose: () => void }) {
  const revoke = useRevokeToken();
  return (
    <Modal title="Revogar token" onClose={onClose}>
      <Muted>
        Revogar o token {token.name}? Clientes que usam este token perdem o acesso imediatamente.
      </Muted>
      {revoke.error && <ErrorText role="alert">{errorMessage(revoke.error)}</ErrorText>}
      <Row $justify="flex-end">
        <Button type="button" onClick={onClose}>
          Cancelar
        </Button>
        <Button
          type="button"
          $variant="danger"
          disabled={revoke.isPending}
          onClick={() => revoke.mutate(token.id, { onSuccess: onClose })}
        >
          Revogar
        </Button>
      </Row>
    </Modal>
  );
}

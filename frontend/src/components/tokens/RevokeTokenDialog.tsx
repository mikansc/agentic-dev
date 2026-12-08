import { ConfirmDialog } from '../../components/ui';
import { useRevokeToken } from '../../hooks/useTokens';
import { errorMessage } from '../../services/api';
import type { PersonalToken } from '../../types/api';

export function RevokeTokenDialog({ token, onClose }: { token: PersonalToken; onClose: () => void }) {
  const revoke = useRevokeToken();
  return (
    <ConfirmDialog
      title="Revogar token"
      message={`Revogar o token ${token.name}? Clientes que usam este token perdem o acesso imediatamente.`}
      confirmLabel="Revogar"
      danger
      pending={revoke.isPending}
      error={revoke.error ? errorMessage(revoke.error) : null}
      onConfirm={() => revoke.mutate(token.id, { onSuccess: onClose })}
      onCancel={onClose}
    />
  );
}

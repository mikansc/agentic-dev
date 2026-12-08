import { Button, CopyableCode, Muted, Modal, Row } from '../../components/ui';
import type { PersonalTokenIssued } from '../../types/api';

/** The only place the token value appears; closing drops it for good. */
export function TokenRevealDialog({ token, onClose }: { token: PersonalTokenIssued; onClose: () => void }) {
  return (
    <Modal title="Token gerado" onClose={onClose} $size="md">
      <Muted>
        Token <strong>{token.name}</strong>. <strong>Copie agora: este valor não será exibido de novo.</strong>
      </Muted>
      <CopyableCode value={token.token} ariaLabel="Copiar valor do token" />
      <Row $justify="flex-end">
        <Button type="button" $variant="primary" onClick={onClose}>
          Concluir
        </Button>
      </Row>
    </Modal>
  );
}

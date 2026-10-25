import { Check, Copy } from 'lucide-react';
import { useState } from 'react';
import { Button, Input, Muted, Row } from '../../styles/ui';
import type { PersonalTokenIssued } from '../../types/api';
import { Modal } from '../layout/Modal';

/** The only place the token value appears; closing drops it for good. */
export function TokenRevealDialog({ token, onClose }: { token: PersonalTokenIssued; onClose: () => void }) {
  const [copied, setCopied] = useState(false);
  const copy = () => {
    void navigator.clipboard?.writeText(token.token).then(() => setCopied(true));
  };
  return (
    <Modal title="Token gerado" onClose={onClose}>
      <Muted>
        Token <strong>{token.name}</strong>. <strong>Copie agora: este valor não será exibido de novo.</strong>
      </Muted>
      <Row $gap={2} style={{ flexWrap: 'nowrap' }}>
        <Input readOnly value={token.token} aria-label="Valor do token" onFocus={(e) => e.target.select()} />
        <Button type="button" onClick={copy}>
          {copied ? <Check size={14} /> : <Copy size={14} />} {copied ? 'Copiado' : 'Copiar'}
        </Button>
      </Row>
      <Row $justify="flex-end">
        <Button type="button" $variant="primary" onClick={onClose}>
          Concluir
        </Button>
      </Row>
    </Modal>
  );
}

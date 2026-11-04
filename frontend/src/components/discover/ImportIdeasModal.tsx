import { ArrowLeft } from 'lucide-react';
import { useState } from 'react';
import styled from 'styled-components';
import { Button, Muted, Row } from '../../styles/ui';
import { Modal } from '../layout/Modal';
import { IDEA_SOURCES, type IdeaSource } from './ideaSources';

const SourceList = styled.ul`
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: ${({ theme }) => theme.space(2)};
`;

const SourceItem = styled.li`
  display: flex;
  align-items: center;
  gap: ${({ theme }) => theme.space(3)};
  padding: 10px 12px;
  border: 1px solid ${({ theme }) => theme.colors.border};
  border-radius: ${({ theme }) => theme.radii.sm};
`;

const SourceText = styled.div`
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
`;

/** Lists the idea sources and opens the screen of the chosen one, which hands the text back by `onImport`. */
export function ImportIdeasModal({
  projectId,
  onClose,
  onImport,
  sources = IDEA_SOURCES,
}: {
  projectId: string;
  onClose: () => void;
  onImport: (text: string) => void;
  sources?: IdeaSource[];
}) {
  const [source, setSource] = useState<IdeaSource | null>(null);

  return (
    <Modal title="Importar ideias" onClose={onClose}>
      {source ? (
        <>
          <Row>
            <Button type="button" $variant="ghost" onClick={() => setSource(null)}>
              <ArrowLeft size={14} aria-hidden /> Voltar
            </Button>
            <strong>{source.label}</strong>
          </Row>
          <source.Screen projectId={projectId} onImport={onImport} />
        </>
      ) : (
        <SourceList aria-label="Fontes de ideias">
          {sources.map((item) => (
            <SourceItem key={item.id}>
              <SourceText>
                <strong>{item.label}</strong>
                <Muted>{item.description}</Muted>
              </SourceText>
              <Button type="button" aria-label={`Abrir ${item.label}`} onClick={() => setSource(item)}>
                Abrir
              </Button>
            </SourceItem>
          ))}
        </SourceList>
      )}
    </Modal>
  );
}

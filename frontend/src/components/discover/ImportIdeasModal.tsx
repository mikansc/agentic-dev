import { ArrowLeft } from 'lucide-react';
import { useState } from 'react';
import { Button, InsetCard, Modal, Muted, PlainList, Row, Stack, Text } from '../ui';
import { IDEA_SOURCES, type IdeaSource } from './ideaSources';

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
            <Text $weight={600}>{source.label}</Text>
          </Row>
          <source.Screen projectId={projectId} onImport={onImport} />
        </>
      ) : (
        <PlainList aria-label="Fontes de ideias" $gap={2}>
          {sources.map((item) => (
            <InsetCard
              as="li"
              key={item.id}
              $row
              $align="center"
              $gap={3}
              $padding={3}
              $radius="sm"
              $surface="surface"
            >
              <Stack $gap={0} style={{ flex: 1, minWidth: 0 }}>
                <Text $weight={600}>{item.label}</Text>
                <Muted>{item.description}</Muted>
              </Stack>
              <Button type="button" aria-label={`Abrir ${item.label}`} onClick={() => setSource(item)}>
                Abrir
              </Button>
            </InsetCard>
          ))}
        </PlainList>
      )}
    </Modal>
  );
}

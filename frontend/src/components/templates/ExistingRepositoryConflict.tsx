import type { GitHubRepository } from '../../types/api';
import { Button, InlineCode, Muted, Notice, Row, Stack, Text } from '../ui';

interface Props {
  detail: string;
  /** The repository GitHub says already exists; null when the token cannot see it (D18). */
  existingRepo: GitHubRepository | null;
  linking: boolean;
  onLink: () => void;
}

/** 409 `repo_already_exists`: the filled form stays and the visible repository can be linked (RF-07, D18). */
export function ExistingRepositoryConflict({ detail, existingRepo, linking, onLink }: Props) {
  return (
    <Notice $tone="danger" role="alert">
      <Stack $gap={2}>
        <Text as="strong" $size="base" $weight={600}>
          Já existe um repositório com esse nome
        </Text>
        <Muted>{detail}</Muted>
        {existingRepo ? (
          <>
            <Muted>
              Repositório existente: <InlineCode>{existingRepo.full_name}</InlineCode>
            </Muted>
            <Row>
              <Button type="button" $variant="primary" disabled={linking} onClick={onLink}>
                Vincular repositório existente
              </Button>
            </Row>
          </>
        ) : (
          <Muted>O repositório existente não está acessível para vinculação. Escolha outro nome e tente de novo.</Muted>
        )}
      </Stack>
    </Notice>
  );
}

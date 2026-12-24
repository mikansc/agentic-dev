import { useState } from 'react';
import type { HandoffCheckResult, HandoffFileChange, HandoffFileRef, HandoffRefs } from '../../types/api';
import { Badge, BulletList, Button, DividedSection, Muted, Row, SmartLink, Stack, Text } from '../ui';

const CHANGE_LABEL: Record<HandoffFileChange, string> = {
  created: 'criado',
  modified: 'modificado',
  deleted: 'removido',
  renamed: 'renomeado',
};

const RESULT_LABEL: Record<HandoffCheckResult, { label: string; tone: 'success' | 'danger' | 'neutral' }> = {
  passed: { label: 'passou', tone: 'success' },
  failed: { label: 'falhou', tone: 'danger' },
  not_run: { label: 'não executado', tone: 'neutral' },
};

export const REPORTED_BY_AGENT = 'informado pelo agente';

/** How many references a version carries: files, commits, the PR and the checks. */
export function refsCount(refs: HandoffRefs | null | undefined): number {
  if (!refs) return 0;
  return refs.files.length + refs.commits.length + (refs.pr_url ? 1 : 0) + refs.checks.length;
}

function FileItem({ file }: { file: HandoffFileRef }) {
  const change = file.change && file.change !== 'modified' ? file.change : null;
  return (
    <li>
      <Row $wrap>
        <Text $mono $size="sm" $overflowWrap="anywhere">
          {file.path}
        </Text>
        {change && (
          <Badge $tone={change === 'deleted' ? 'danger' : 'info'}>{CHANGE_LABEL[change]}</Badge>
        )}
      </Row>
      {file.previous_path && (
        <Muted $overflowWrap="anywhere">
          anterior: <Text $mono $size="sm" $tone="muted">{file.previous_path}</Text>
        </Muted>
      )}
      {file.note && <Muted $whiteSpace="pre-wrap">{file.note}</Muted>}
    </li>
  );
}

function FileGroup({ title, files }: { title: string; files: HandoffFileRef[] }) {
  if (files.length === 0) return null;
  return (
    <DividedSection $gap={1}>
      <Text as="h5" $size="md" $weight={600}>
        {title} ({files.length})
      </Text>
      <BulletList $gap={1}>
        {files.map((f) => (
          <FileItem key={`${f.access}:${f.path}`} file={f} />
        ))}
      </BulletList>
    </DividedSection>
  );
}

/**
 * "Referências (N)" of a handoff version (epic 3d19367b, D8): collapsed by default, read-only, every item
 * rendered (no virtualization). Renders nothing for a version without references.
 */
export function HandoffReferences({ refs }: { refs: HandoffRefs | null | undefined }) {
  const [open, setOpen] = useState(false);
  const count = refsCount(refs);
  if (!refs || count === 0) return null;
  const changed = refs.files.filter((f) => f.access === 'changed');
  const read = refs.files.filter((f) => f.access === 'read');

  return (
    <Stack $gap={1} data-testid="handoff-references">
      <div>
        <Button type="button" $variant="ghost" aria-expanded={open} onClick={() => setOpen((v) => !v)}>
          Referências ({count})
        </Button>
      </div>
      {open && (
        <Stack $gap={2}>
          <FileGroup title="Alterados" files={changed} />
          <FileGroup title="Lidos e relevantes" files={read} />
          {refs.commits.length > 0 && (
            <DividedSection $gap={1}>
              <Text as="h5" $size="md" $weight={600}>
                Commits ({refs.commits.length})
              </Text>
              <BulletList $gap={1}>
                {refs.commits.map((c) => (
                  <li key={c.sha}>
                    {c.url ? (
                      <SmartLink href={c.url}>
                        <Text $mono $size="sm">
                          {c.sha.slice(0, 7)}
                        </Text>
                      </SmartLink>
                    ) : (
                      <Text $mono $size="sm">
                        {c.sha.slice(0, 7)}
                      </Text>
                    )}
                    {c.note && <Muted $whiteSpace="pre-wrap">{c.note}</Muted>}
                  </li>
                ))}
              </BulletList>
            </DividedSection>
          )}
          {refs.pr_url && (
            <DividedSection $gap={1}>
              <Text as="h5" $size="md" $weight={600}>
                Pull request
              </Text>
              <SmartLink href={refs.pr_url}>{refs.pr_url}</SmartLink>
            </DividedSection>
          )}
          {refs.checks.length > 0 && (
            <DividedSection $gap={1}>
              <Row $wrap>
                <Text as="h5" $size="md" $weight={600}>
                  Testes e lint ({refs.checks.length})
                </Text>
                <Badge $tone="neutral">{REPORTED_BY_AGENT}</Badge>
              </Row>
              <BulletList $gap={1}>
                {refs.checks.map((c, i) => (
                  <li key={`${c.name}:${i}`}>
                    <Row $wrap>
                      <Text $size="sm">{c.name}</Text>
                      <Badge $tone={RESULT_LABEL[c.result].tone}>{RESULT_LABEL[c.result].label}</Badge>
                    </Row>
                    {c.note && <Muted $whiteSpace="pre-wrap">{c.note}</Muted>}
                  </li>
                ))}
              </BulletList>
            </DividedSection>
          )}
        </Stack>
      )}
    </Stack>
  );
}

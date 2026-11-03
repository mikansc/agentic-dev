import { useMutation, useQueryClient } from '@tanstack/react-query';
import { AxiosError } from 'axios';
import { ExternalLink, Save } from 'lucide-react';
import { useId, useState, type FormEvent } from 'react';
import styled from 'styled-components';
import { queryKeys } from '../../hooks/useWebSocket';
import { api, errorMessage, type ApiErrorBody } from '../../services/api';
import { repoWebUrl } from '../../services/repoUrl';
import { Button, ErrorText, Input, Label, Muted, Panel, Row, TextArea } from '../../styles/ui';
import type { Project, ProjectUpdate } from '../../types/api';

const NAME_MAX = 200;
const PARALLEL_MIN = 1;
const PARALLEL_MAX = 8;
const SETUP_MAX = 2000;
const SETUP_PLACEHOLDER = 'npm ci && cp "$AGENTIC_ORIGIN_REPO/.env" .';

const Form = styled.form`
  display: flex;
  flex-direction: column;
  gap: ${({ theme }) => theme.space(3)};
  max-width: 640px;
`;

const Field = styled.div`
  display: flex;
  flex-direction: column;
  gap: 4px;
`;

const Section = styled.section`
  display: flex;
  flex-direction: column;
  gap: ${({ theme }) => theme.space(3)};
  padding-top: ${({ theme }) => theme.space(3)};
  border-top: 1px solid ${({ theme }) => theme.colors.border};
  h3 { margin: 0; font-size: 14px; }
`;

const NumberInput = styled(Input)`
  width: 96px;
`;

const RepoRow = styled.div`
  display: flex;
  gap: ${({ theme }) => theme.space(2)};
  > input { flex: 1; min-width: 0; color: ${({ theme }) => theme.colors.textMuted}; }
`;

const LinkButton = styled.a`
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  width: 36px;
  border-radius: ${({ theme }) => theme.radii.sm};
  border: 1px solid ${({ theme }) => theme.colors.border};
  background: ${({ theme }) => theme.colors.surfaceRaised};
  color: ${({ theme }) => theme.colors.textMuted};
  &:hover { border-color: ${({ theme }) => theme.colors.primary}; color: ${({ theme }) => theme.colors.text}; }
`;

function normalizeDescription(value: string): string | null {
  return value.trim() ? value : null;
}

function nameError(name: string): string | null {
  if (!name) return 'Informe o nome do projeto.';
  if (name.length > NAME_MAX) return `Use no máximo ${NAME_MAX} caracteres.`;
  return null;
}

function parallelError(value: string): string | null {
  const n = Number(value);
  if (!value.trim() || !Number.isInteger(n) || n < PARALLEL_MIN || n > PARALLEL_MAX) {
    return `Use um número inteiro de ${PARALLEL_MIN} a ${PARALLEL_MAX}.`;
  }
  return null;
}

function normalizeSetup(value: string): string | null {
  return value.trim() ? value : null;
}

type ServerField = 'max_parallel' | 'worktree_setup_command' | 'adr_dir';

/** Messages of a 422 keyed by the runner fields in their `loc`; null when the error is not one of those. */
function fieldErrorsOf(error: unknown): Partial<Record<ServerField, string>> | null {
  if (!(error instanceof AxiosError) || error.response?.status !== 422) return null;
  const detail = (error.response.data as ApiErrorBody | undefined)?.detail;
  if (!Array.isArray(detail)) return null;
  const errors: Partial<Record<ServerField, string>> = {};
  for (const item of detail as { loc?: unknown[]; msg: string }[]) {
    const field = item.loc?.[1];
    if (field === 'max_parallel' || field === 'worktree_setup_command' || field === 'adr_dir') errors[field] ??= item.msg;
  }
  return Object.keys(errors).length ? errors : null;
}

interface Saved {
  name: string;
  description: string;
  maxParallel: number;
  setupCommand: string;
  adrDir: string;
}

function savedOf(project: Project): Saved {
  return {
    name: project.name,
    description: project.description ?? '',
    maxParallel: project.max_parallel ?? 2,
    setupCommand: project.worktree_setup_command ?? '',
    adrDir: project.adr_dir ?? 'docs/adr',
  };
}

interface Props {
  project: Project;
}

/**
 * Edits the project name, description and runner execution settings (feature 028).
 * Initialised once: runner status updates must not overwrite typing.
 */
export function ProjectSettingsForm({ project }: Props) {
  const queryClient = useQueryClient();
  const errorId = useId();
  const repoId = useId();
  const runnerHeadingId = useId();
  const parallelHelpId = useId();
  const parallelErrorId = useId();
  const setupHelpId = useId();
  const setupErrorId = useId();
  const adrHelpId = useId();
  const adrErrorId = useId();
  const [saved, setSavedValues] = useState<Saved>(() => savedOf(project));
  const [name, setName] = useState(saved.name);
  const [description, setDescription] = useState(saved.description);
  const [maxParallel, setMaxParallel] = useState(String(saved.maxParallel));
  const [setupCommand, setSetupCommand] = useState(saved.setupCommand);
  const [adrDir, setAdrDir] = useState(saved.adrDir);
  const [touched, setTouched] = useState(false);
  const [justSaved, setJustSaved] = useState(false);

  const normalizedName = name.trim();
  const normalizedDescription = normalizeDescription(description);
  const normalizedSetup = normalizeSetup(setupCommand);
  const error = nameError(normalizedName);
  const localParallelError = parallelError(maxParallel);
  const parallelChanged = !localParallelError && Number(maxParallel) !== saved.maxParallel;
  const setupChanged = normalizedSetup !== normalizeSetup(saved.setupCommand);
  const adrChanged = adrDir.trim() !== saved.adrDir;
  const dirty =
    normalizedName !== saved.name ||
    normalizedDescription !== normalizeDescription(saved.description) ||
    maxParallel.trim() !== String(saved.maxParallel) ||
    setupChanged ||
    adrChanged;
  const invalid = Boolean(error || localParallelError || setupCommand.length > SETUP_MAX || !adrDir.trim());

  const save = useMutation({
    mutationFn: () => {
      // Name and description always; the runner settings only when they change (feature 028).
      const body: ProjectUpdate = { name: normalizedName, description: normalizedDescription };
      if (parallelChanged) body.max_parallel = Number(maxParallel);
      if (setupChanged) body.worktree_setup_command = normalizedSetup;
      if (adrChanged) body.adr_dir = adrDir.trim();
      return api.updateProject(project.id, body);
    },
    onSuccess: (updated) => {
      queryClient.setQueryData(queryKeys.project(project.id), updated);
      queryClient.setQueryData<Project[]>(queryKeys.projects, (list) =>
        list?.map((p) => (p.id === updated.id ? updated : p)),
      );
      void queryClient.invalidateQueries({ queryKey: queryKeys.projects });
      const values = savedOf(updated);
      setSavedValues(values);
      setName(values.name);
      setDescription(values.description);
      setMaxParallel(String(values.maxParallel));
      setSetupCommand(values.setupCommand);
      setAdrDir(values.adrDir);
      setTouched(false);
      setJustSaved(true);
    },
  });

  const edited = () => {
    setJustSaved(false);
    save.reset();
  };

  const submit = (e: FormEvent) => {
    e.preventDefault();
    setTouched(true);
    if (dirty && !invalid && !save.isPending) save.mutate();
  };

  const discard = () => {
    setName(saved.name);
    setDescription(saved.description);
    setMaxParallel(String(saved.maxParallel));
    setSetupCommand(saved.setupCommand);
    setAdrDir(saved.adrDir);
    setTouched(false);
    edited();
  };

  const showError = touched && error;
  const serverErrors = fieldErrorsOf(save.error) ?? {};
  const parallelMessage = localParallelError ?? serverErrors.max_parallel;
  const setupMessage =
    (setupCommand.length > SETUP_MAX ? `Use no máximo ${SETUP_MAX} caracteres.` : null) ?? serverErrors.worktree_setup_command;
  const adrMessage = (adrDir.trim() ? null : 'Informe o diretório.') ?? serverErrors.adr_dir;
  // A 422 on a runner field is shown next to it; anything else as a general alert.
  const generalError = save.error && !fieldErrorsOf(save.error) ? errorMessage(save.error) : null;

  return (
    <Panel>
      <Form onSubmit={submit} noValidate>
        <h2 style={{ margin: 0, fontSize: 16 }}>Configurações do projeto</h2>
        <Field>
          <Label>
            Nome
            <Input
              value={name}
              maxLength={NAME_MAX}
              aria-invalid={showError ? true : undefined}
              aria-describedby={showError ? errorId : undefined}
              onChange={(e) => {
                setName(e.target.value);
                setTouched(true);
                edited();
              }}
            />
          </Label>
          {showError && <ErrorText id={errorId}>{error}</ErrorText>}
        </Field>
        <Label>
          Descrição
          <TextArea
            rows={4}
            value={description}
            onChange={(e) => {
              setDescription(e.target.value);
              edited();
            }}
          />
        </Label>
        <Field>
          <Label htmlFor={repoId}>Repositório</Label>
          <RepoRow>
            {/* readOnly, not disabled: the URL stays focusable and copyable. */}
            <Input id={repoId} readOnly value={project.repo_url} />
            <LinkButton
              href={repoWebUrl(project.repo_url)}
              target="_blank"
              rel="noopener noreferrer"
              aria-label="Abrir repositório em nova aba"
              title="Abrir repositório em nova aba"
            >
              <ExternalLink size={16} aria-hidden />
            </LinkButton>
          </RepoRow>
        </Field>
        <Section aria-labelledby={runnerHeadingId}>
          <h3 id={runnerHeadingId}>Execução no runner</h3>
          <Field>
            <Label>
              Jobs em paralelo por runner
              <NumberInput
                type="number"
                inputMode="numeric"
                min={PARALLEL_MIN}
                max={PARALLEL_MAX}
                step={1}
                value={maxParallel}
                aria-invalid={parallelMessage ? true : undefined}
                aria-describedby={parallelMessage ? `${parallelErrorId} ${parallelHelpId}` : parallelHelpId}
                onChange={(e) => {
                  setMaxParallel(e.target.value);
                  edited();
                }}
              />
            </Label>
            {parallelMessage && <ErrorText id={parallelErrorId}>{parallelMessage}</ErrorText>}
            <Muted id={parallelHelpId}>
              Jobs de cards e de épicos que cada runner executa ao mesmo tempo, cada um na sua cópia de trabalho. 1 = um por vez.
            </Muted>
          </Field>
          <Field>
            <Label>
              Comando de setup da cópia de trabalho
              <TextArea
                rows={3}
                maxLength={SETUP_MAX}
                spellCheck={false}
                placeholder={SETUP_PLACEHOLDER}
                value={setupCommand}
                aria-invalid={setupMessage ? true : undefined}
                aria-describedby={setupMessage ? `${setupErrorId} ${setupHelpId}` : setupHelpId}
                onChange={(e) => {
                  setSetupCommand(e.target.value);
                  edited();
                }}
              />
            </Label>
            {setupMessage && <ErrorText id={setupErrorId}>{setupMessage}</ErrorText>}
            <Muted id={setupHelpId}>
              Executado dentro de cada cópia nova, antes dos agentes. Se falhar, o job falha e o setup roda de novo na
              próxima tentativa. Limite de 30 minutos.
            </Muted>
          </Field>
        </Section>
        <Field>
          <Label>
            Diretório de ADRs
            <Input
              value={adrDir}
              maxLength={200}
              spellCheck={false}
              aria-invalid={adrMessage ? true : undefined}
              aria-describedby={adrMessage ? `${adrErrorId} ${adrHelpId}` : adrHelpId}
              onChange={(e) => {
                setAdrDir(e.target.value);
                edited();
              }}
            />
          </Label>
          {adrMessage && <ErrorText id={adrErrorId}>{adrMessage}</ErrorText>}
          <Muted id={adrHelpId}>
            Onde as ADRs das decisões técnicas são gravadas na feature branch ao aprovar um épico. Caminho relativo ao
            repositório.
          </Muted>
        </Field>
        <Row>
          <Button type="submit" $variant="primary" disabled={!dirty || invalid || save.isPending}>
            <Save size={14} /> Salvar
          </Button>
          <Button type="button" $variant="ghost" disabled={!dirty || save.isPending} onClick={discard}>
            Descartar alterações
          </Button>
          <Muted role="status">{justSaved ? 'Alterações salvas' : ''}</Muted>
        </Row>
        {generalError && <ErrorText role="alert">{generalError}</ErrorText>}
      </Form>
    </Panel>
  );
}

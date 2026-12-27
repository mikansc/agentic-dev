import { Send } from 'lucide-react';
import { useState, type FormEvent } from 'react';
import styled from 'styled-components';
import {
  Badge,
  Button,
  CheckboxField,
  Input,
  Muted,
  Panel,
  PlainList,
  RadioField,
  Row,
  Stack,
  Text,
} from '../ui';
import type { DiscoverAnswer, DiscoverQuestion } from '../../types/api';

interface Draft {
  selected: string[];
  other: string;
}

const isAnswered = (d: Draft) => d.selected.length > 0 || d.other.trim().length > 0;

const QuestionTitle = styled(Text)`
  margin-bottom: ${({ theme }) => theme.space(1)};
`;

const HeaderBadge = styled(Badge)`
  margin-right: ${({ theme }) => theme.space(2)};
`;

const AnswersList = styled(PlainList)`
  padding-left: 1.2em;
  font-size: ${({ theme }) => theme.fontSize.md};
`;

const QuestionFieldset = styled(Stack)`
  margin: 0;
  padding: 0;
  border: none;
  min-width: 0;
`;

const QuestionLegend = styled(Text)`
  padding: 0;
  margin-bottom: ${({ theme }) => theme.space(1.5)};
`;

const RecommendedBadge = styled(Badge)`
  margin-left: ${({ theme }) => theme.space(1.5)};
`;

const OtherRow = styled(Row)`
  padding: 0 ${({ theme }) => theme.space(2)};
`;

const OtherInput = styled(Input)`
  flex: 1;
`;

interface Props {
  questions: DiscoverQuestion[];
  /** Read-only mode: the answers already sent for this card (or none recorded). */
  answered?: boolean;
  answers?: DiscoverAnswer[];
  onSubmit?: (answers: DiscoverAnswer[]) => void;
  /** Blocks sending (runner offline, request in flight) without hiding the choices. */
  disabled?: boolean;
  /** Distinguishes the radio groups of different cards on the page. */
  name?: string;
}

/** The agent's structured questions: one option (radio) or several (checkbox) each, plus a free "Outro". */
export function QuestionCard({ questions, answered = false, answers, onSubmit, disabled = false, name = 'q' }: Props) {
  const [drafts, setDrafts] = useState<Draft[]>(() => questions.map(() => ({ selected: [], other: '' })));

  if (answered) {
    return (
      <Panel
        as="div"
        role="group"
        aria-label="Perguntas respondidas"
        data-testid="question-card-answered"
        $gap={4}
        $padding={3}
      >
        {questions.map((q, index) => {
          const answer = answers?.find((a) => a.index === index);
          const chosen = [...(answer?.selected ?? []), ...(answer?.other?.trim() ? [`Outro: ${answer.other.trim()}`] : [])];
          return (
            <Stack key={index} $gap={1}>
              <QuestionTitle as="div" $weight={600} $size="base">
                <HeaderBadge $tone="primary">{q.header}</HeaderBadge>
                {q.question}
              </QuestionTitle>
              {chosen.length > 0 ? (
                <AnswersList $bullets $gap={0}>
                  {chosen.map((c) => (
                    <li key={c}>{c}</li>
                  ))}
                </AnswersList>
              ) : (
                <Muted>Respondida.</Muted>
              )}
            </Stack>
          );
        })}
      </Panel>
    );
  }

  const set = (index: number, next: Draft) => setDrafts((all) => all.map((d, i) => (i === index ? next : d)));
  const complete = drafts.every(isAnswered);

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!complete || disabled) return;
    onSubmit?.(
      drafts.map((d, index) => ({ index, selected: d.selected, other: d.other.trim() ? d.other.trim() : null })),
    );
  };

  return (
    <Panel as="form" onSubmit={submit} aria-label="Perguntas do agente" data-testid="question-card" $gap={4} $padding={3}>
      {questions.map((q, index) => {
        const draft = drafts[index]!;
        const group = `${name}-${index}`;
        return (
          <QuestionFieldset as="fieldset" key={index} $gap={1}>
            <QuestionLegend as="legend" $weight={600} $size="base">
              <HeaderBadge $tone="primary">{q.header}</HeaderBadge>
              {q.question}
            </QuestionLegend>
            {q.options.map((option) => {
              const checked = draft.selected.includes(option.label);
              const toggle = () => {
                if (q.multiSelect) {
                  const selected = checked ? draft.selected.filter((l) => l !== option.label) : [...draft.selected, option.label];
                  set(index, { ...draft, selected });
                } else {
                  // One answer per single-choice question: picking an option replaces "Outro".
                  set(index, { selected: [option.label], other: '' });
                }
              };
              const label = (
                <>
                  <strong>{option.label}</strong>
                  {option.recommended && (
                    <RecommendedBadge $tone="success">
                      Recomendada
                    </RecommendedBadge>
                  )}
                  {option.description && (
                    <>
                      <br />
                      <Muted>{option.description}</Muted>
                    </>
                  )}
                </>
              );
              return q.multiSelect ? (
                <CheckboxField
                  key={option.label}
                  name={group}
                  checked={checked}
                  onChange={toggle}
                  aria-label={option.label}
                  label={label}
                />
              ) : (
                <RadioField
                  key={option.label}
                  name={group}
                  checked={checked}
                  onChange={toggle}
                  aria-label={option.label}
                  label={label}
                  $selected={checked}
                />
              );
            })}
            <OtherRow $gap={2}>
              <Muted>Outro</Muted>
              <OtherInput
                aria-label={`Outro — ${q.header}`}
                value={draft.other}
                placeholder="Escreva outra resposta"
                onChange={(e) =>
                  set(index, { selected: q.multiSelect ? draft.selected : [], other: e.target.value })
                }
              />
            </OtherRow>
          </QuestionFieldset>
        );
      })}
      <Button type="submit" $variant="primary" disabled={!complete || disabled}>
        <Send size={14} aria-hidden /> Enviar respostas
      </Button>
    </Panel>
  );
}

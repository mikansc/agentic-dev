import { Send } from 'lucide-react';
import { useState, type FormEvent } from 'react';
import styled from 'styled-components';
import { Button, Input, Muted } from '../../styles/ui';
import type { DiscoverAnswer, DiscoverQuestion } from '../../types/api';

const Card = styled.form`
  display: flex;
  flex-direction: column;
  gap: ${({ theme }) => theme.space(4)};
  padding: ${({ theme }) => theme.space(3)};
  border: 1px solid ${({ theme }) => theme.colors.border};
  border-radius: ${({ theme }) => theme.radii.md};
  background: ${({ theme }) => theme.colors.surface};
`;

const Question = styled.fieldset`
  margin: 0;
  padding: 0;
  border: none;
  display: flex;
  flex-direction: column;
  gap: 6px;
  legend { padding: 0; margin-bottom: 6px; font-weight: 600; font-size: 14px; }
`;

const Chip = styled.span`
  display: inline-block;
  margin-right: 8px;
  padding: 1px 8px;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 500;
  color: ${({ theme }) => theme.colors.primary};
  background: ${({ theme }) => theme.colors.primaryMuted};
  vertical-align: middle;
`;

const Option = styled.label<{ $chosen?: boolean }>`
  display: flex;
  gap: 8px;
  align-items: flex-start;
  padding: 6px 8px;
  border-radius: ${({ theme }) => theme.radii.sm};
  border: 1px solid ${({ $chosen, theme }) => ($chosen ? theme.colors.primary : 'transparent')};
  cursor: pointer;
  font-size: 13px;
  &:hover { background: ${({ theme }) => theme.colors.surfaceRaised}; }
  input { margin-top: 3px; }
`;

const Recommended = styled.span`
  margin-left: 6px;
  font-size: 11px;
  color: ${({ theme }) => theme.colors.success};
`;

const Other = styled.label`
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 0 8px;
  font-size: 13px;
  color: ${({ theme }) => theme.colors.textMuted};
`;

const Chosen = styled.ul`
  margin: 0;
  padding-left: 1.2em;
  font-size: 13px;
`;

interface Draft {
  selected: string[];
  other: string;
}

const isAnswered = (d: Draft) => d.selected.length > 0 || d.other.trim().length > 0;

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
      <Card as="div" aria-label="Perguntas respondidas" data-testid="question-card-answered">
        {questions.map((q, index) => {
          const answer = answers?.find((a) => a.index === index);
          const chosen = [...(answer?.selected ?? []), ...(answer?.other?.trim() ? [`Outro: ${answer.other.trim()}`] : [])];
          return (
            <div key={index}>
              <div style={{ fontWeight: 600, fontSize: 14, marginBottom: 4 }}>
                <Chip>{q.header}</Chip>
                {q.question}
              </div>
              {chosen.length > 0 ? (
                <Chosen>
                  {chosen.map((c) => (
                    <li key={c}>{c}</li>
                  ))}
                </Chosen>
              ) : (
                <Muted>Respondida.</Muted>
              )}
            </div>
          );
        })}
      </Card>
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
    <Card onSubmit={submit} aria-label="Perguntas do agente" data-testid="question-card">
      {questions.map((q, index) => {
        const draft = drafts[index]!;
        const group = `${name}-${index}`;
        return (
          <Question key={index}>
            <legend>
              <Chip>{q.header}</Chip>
              {q.question}
            </legend>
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
              return (
                <Option key={option.label} $chosen={checked}>
                  <input
                    type={q.multiSelect ? 'checkbox' : 'radio'}
                    name={group}
                    checked={checked}
                    onChange={toggle}
                    aria-label={option.label}
                  />
                  <span>
                    <strong>{option.label}</strong>
                    {option.recommended && <Recommended>Recomendada</Recommended>}
                    {option.description && (
                      <>
                        <br />
                        <Muted>{option.description}</Muted>
                      </>
                    )}
                  </span>
                </Option>
              );
            })}
            <Other>
              Outro
              <Input
                aria-label={`Outro — ${q.header}`}
                value={draft.other}
                placeholder="Escreva outra resposta"
                onChange={(e) =>
                  set(index, { selected: q.multiSelect ? draft.selected : [], other: e.target.value })
                }
              />
            </Other>
          </Question>
        );
      })}
      <div>
        <Button type="submit" $variant="primary" disabled={!complete || disabled}>
          <Send size={14} aria-hidden /> Enviar respostas
        </Button>
      </div>
    </Card>
  );
}

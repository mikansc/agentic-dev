import type { Epic } from '../../types/api';
import { Badge, CheckboxField, Fieldset, Muted, Row, Stack } from '../ui';

interface Props {
  epic: Epic;
  decisionKeys: string[];
  requirementRefs: string[];
  onDecisionKeys: (keys: string[]) => void;
  onRequirementRefs: (refs: string[]) => void;
  disabled?: boolean;
}

function toggle(list: string[], value: string, checked: boolean): string[] {
  if (checked) return list.includes(value) ? list : [...list, value];
  return list.filter((item) => item !== value);
}

/**
 * Optional manual links of a card to its epic: the active technical decisions and the requirements the PRD cites
 * (`Epic.requirement_ids`). A decision removed after it was linked stays listed, with the **removida** seal, only
 * while it is selected: it can be unlinked but never linked again. Citations that are not PRD IDs (written by the
 * card generator) stay in the card untouched and are only mentioned.
 */
export function CardRefsPicker({ epic, decisionKeys, requirementRefs, onDecisionKeys, onRequirementRefs, disabled }: Props) {
  const removedLinked = decisionKeys.filter((key) => epic.removed_decision_keys.includes(key));
  const keptCitations = requirementRefs.filter((ref) => !epic.requirement_ids.includes(ref));
  return (
    <Stack $gap={3}>
      <Fieldset disabled={disabled}>
        <legend>Decisões técnicas (opcional)</legend>
        {epic.decisions.length === 0 && removedLinked.length === 0 && (
          <Muted>Este épico ainda não tem decisões técnicas ativas.</Muted>
        )}
        {epic.decisions.map((decision) => (
          <CheckboxField
            key={decision.key}
            label={`${decision.key} · ${decision.current.title}`}
            checked={decisionKeys.includes(decision.key)}
            onChange={(e) => onDecisionKeys(toggle(decisionKeys, decision.key, e.target.checked))}
          />
        ))}
        {removedLinked.map((key) => (
          <Row key={key} $gap={2} $align="center">
            <CheckboxField
              label={key}
              checked
              onChange={() => onDecisionKeys(toggle(decisionKeys, key, false))}
            />
            <Badge $tone="warning">removida</Badge>
          </Row>
        ))}
      </Fieldset>
      <Fieldset disabled={disabled}>
        <legend>Requisitos do PRD (opcional)</legend>
        {epic.requirement_ids.length === 0 && (
          <Muted>
            Nenhum requisito (RF-, RNF- ou US-) foi detectado no PRD deste épico. O card pode ser salvo sem vínculos de
            requisitos.
          </Muted>
        )}
        {epic.requirement_ids.map((id) => (
          <CheckboxField
            key={id}
            label={id}
            checked={requirementRefs.includes(id)}
            onChange={(e) => onRequirementRefs(toggle(requirementRefs, id, e.target.checked))}
          />
        ))}
        {keptCitations.length > 0 && <Muted>Citações mantidas no card: {keptCitations.join(' · ')}</Muted>}
      </Fieldset>
    </Stack>
  );
}

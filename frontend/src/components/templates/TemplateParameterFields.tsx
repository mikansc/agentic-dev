import type { TemplateParameterType } from '../../types/api';
import {
  Button,
  CheckboxField,
  ErrorText,
  FormGrid,
  Input,
  Label,
  Select,
  Stack,
  Text,
  TextArea,
} from '../ui';
import { parseOptions, type TemplateErrors, type TemplateParameterDraft } from './templateDraft';

interface Props {
  parameters: TemplateParameterDraft[];
  errors: TemplateErrors;
  onChange: (index: number, patch: Partial<TemplateParameterDraft>) => void;
  onRemove: (index: number) => void;
  onAdd: () => void;
}

/** Backend messages that point at a parameter but not at one of the fields rendered explicitly. */
function extraErrors(errors: TemplateErrors, index: number): string[] {
  const prefix = `param.${index}`;
  const known = new Set(['name', 'options', 'default']);
  return [
    ...new Set(
      Object.entries(errors)
        .filter(
          ([key]) => key === prefix || (key.startsWith(`${prefix}.`) && !known.has(key.slice(prefix.length + 1))),
        )
        .map(([, message]) => message),
    ),
  ];
}

const PARAMETER_TYPES: { value: TemplateParameterType; label: string }[] = [
  { value: 'string', label: 'Texto' },
  { value: 'boolean', label: 'Booleano' },
  { value: 'select', label: 'Seleção' },
];

/** Declared parameters of a template, edited as rows of the assisted form (D1, D6). */
export function TemplateParameterFields({ parameters, errors, onChange, onRemove, onAdd }: Props) {
  return (
    <Stack $gap={3}>
      {parameters.length === 0 && (
        <Text $size="sm" $tone="muted">
          Nenhum parâmetro declarado. O template ainda pode usar as variáveis embutidas.
        </Text>
      )}
      {parameters.map((parameter, index) => {
        const id = `template-param-${index}`;
        const options = parseOptions(parameter.options);
        const selectedDefault = typeof parameter.default === 'string' ? parameter.default : '';
        const invalidDefault = selectedDefault !== '' && !options.includes(selectedDefault);
        const extras = extraErrors(errors, index);
        return (
          <Stack key={parameter.key} $gap={2} role="group" aria-label={`Parâmetro ${index + 1}`}>
            <Stack $gap={2}>
              <Text as="strong" $size="base" $weight={600}>
                Parâmetro {index + 1}
              </Text>
              <FormGrid>
                <Stack $gap={1}>
                  <Label htmlFor={`${id}-name`}>Nome do parâmetro *</Label>
                  <Input
                    id={`${id}-name`}
                    value={parameter.name}
                    placeholder="service"
                    onChange={(event) => onChange(index, { name: event.target.value })}
                  />
                  {errors[`param.${index}.name`] && (
                    <ErrorText role="alert">{errors[`param.${index}.name`]}</ErrorText>
                  )}
                </Stack>
                <Stack $gap={1}>
                  <Label htmlFor={`${id}-type`}>Tipo do parâmetro</Label>
                  <Select
                    id={`${id}-type`}
                    value={parameter.type}
                    onChange={(event) =>
                      onChange(index, {
                        type: event.target.value as TemplateParameterType,
                        default: null,
                      })
                    }
                  >
                    {PARAMETER_TYPES.map((type) => (
                      <option key={type.value} value={type.value}>
                        {type.label}
                      </option>
                    ))}
                  </Select>
                </Stack>
                <Stack $gap={1}>
                  <Label htmlFor={`${id}-label`}>Rótulo</Label>
                  <Input
                    id={`${id}-label`}
                    value={parameter.label}
                    onChange={(event) => onChange(index, { label: event.target.value })}
                  />
                </Stack>
                <Stack $gap={1}>
                  <Label htmlFor={`${id}-description`}>Descrição do parâmetro</Label>
                  <Input
                    id={`${id}-description`}
                    value={parameter.description}
                    onChange={(event) => onChange(index, { description: event.target.value })}
                  />
                </Stack>
              </FormGrid>
              <CheckboxField
                label="Obrigatório"
                checked={parameter.required}
                onChange={(event) => onChange(index, { required: event.target.checked })}
              />
            </Stack>

            {parameter.type === 'select' && (
              <Stack $gap={2}>
                <Stack $gap={1}>
                  <Label htmlFor={`${id}-options`}>Opções (uma por linha)</Label>
                  <TextArea
                    id={`${id}-options`}
                    rows={3}
                    value={parameter.options}
                    placeholder={'node\npython'}
                    onChange={(event) => onChange(index, { options: event.target.value })}
                  />
                  {errors[`param.${index}.options`] && (
                    <ErrorText role="alert">{errors[`param.${index}.options`]}</ErrorText>
                  )}
                </Stack>
                <Stack $gap={1}>
                  <Label htmlFor={`${id}-default`}>Valor padrão</Label>
                  <Select
                    id={`${id}-default`}
                    value={selectedDefault}
                    onChange={(event) => onChange(index, { default: event.target.value })}
                  >
                    <option value="">Nenhum</option>
                    {options.map((option) => (
                      <option key={option} value={option}>
                        {option}
                      </option>
                    ))}
                    {invalidDefault && <option value={selectedDefault}>{selectedDefault} (fora das opções)</option>}
                  </Select>
                  {errors[`param.${index}.default`] && (
                    <ErrorText role="alert">{errors[`param.${index}.default`]}</ErrorText>
                  )}
                </Stack>
              </Stack>
            )}

            {parameter.type === 'boolean' && (
              <Stack $gap={1}>
                <Label htmlFor={`${id}-default`}>Valor padrão</Label>
                <Select
                  id={`${id}-default`}
                  value={parameter.default === null ? '' : parameter.default === true ? 'true' : 'false'}
                  onChange={(event) => {
                    const value = event.target.value;
                    onChange(index, { default: value === '' ? null : value === 'true' });
                  }}
                >
                  <option value="">Sem padrão</option>
                  <option value="true">Verdadeiro</option>
                  <option value="false">Falso</option>
                </Select>
                {errors[`param.${index}.default`] && (
                  <ErrorText role="alert">{errors[`param.${index}.default`]}</ErrorText>
                )}
              </Stack>
            )}

            {parameter.type === 'string' && (
              <Stack $gap={1}>
                <Label htmlFor={`${id}-default`}>Valor padrão</Label>
                <Input
                  id={`${id}-default`}
                  value={typeof parameter.default === 'string' ? parameter.default : ''}
                  onChange={(event) => onChange(index, { default: event.target.value })}
                />
                {errors[`param.${index}.default`] && (
                  <ErrorText role="alert">{errors[`param.${index}.default`]}</ErrorText>
                )}
              </Stack>
            )}

            {extras.map((message) => (
              <ErrorText key={message} role="alert">
                {message}
              </ErrorText>
            ))}
            <Stack $gap={2} $align="flex-start">
              <Button
                type="button"
                $size="sm"
                $variant="ghost"
                aria-label={`Remover parâmetro ${index + 1}`}
                onClick={() => onRemove(index)}
              >
                Remover
              </Button>
            </Stack>
          </Stack>
        );
      })}
      <Stack $gap={2} $align="flex-start">
        <Button type="button" onClick={onAdd}>
          Adicionar parâmetro
        </Button>
      </Stack>
    </Stack>
  );
}

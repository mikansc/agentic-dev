import type { TemplateParameterSpec } from '../../types/api';
import { ErrorText, Input, Label, Muted, Select, Stack, SwitchField } from '../ui';

/** Value of one template parameter while the form is being filled. */
export type TemplateParameterValues = Record<string, string | boolean>;

/** Defaults declared by the template: strings and selects start on their default, booleans on `false`. */
export function defaultParameterValues(parameters: TemplateParameterSpec[]): TemplateParameterValues {
  const values: TemplateParameterValues = {};
  for (const parameter of parameters) {
    if (parameter.type === 'boolean') {
      values[parameter.name] = typeof parameter.default === 'boolean' ? parameter.default : false;
    } else {
      values[parameter.name] = typeof parameter.default === 'string' ? parameter.default : '';
    }
  }
  return values;
}

/** Only what the API accepts: booleans always travel, empty strings and selects are omitted (D15, D16). */
export function parameterPayload(
  parameters: TemplateParameterSpec[],
  values: TemplateParameterValues,
): Record<string, string | boolean> {
  const payload: Record<string, string | boolean> = {};
  for (const parameter of parameters) {
    const value = values[parameter.name];
    if (parameter.type === 'boolean') {
      payload[parameter.name] = value === true;
    } else if (typeof value === 'string' && value !== '') {
      payload[parameter.name] = value;
    }
  }
  return payload;
}

function parameterLabel(parameter: TemplateParameterSpec): string {
  return parameter.label?.trim() || parameter.name;
}

interface Props {
  parameters: TemplateParameterSpec[];
  values: TemplateParameterValues;
  errors: Record<string, string>;
  onChange: (name: string, value: string | boolean) => void;
}

/** Dynamic form generated from the selected template's `parameters` (D15). */
export function TemplateParameters({ parameters, values, errors, onChange }: Props) {
  if (parameters.length === 0) {
    return <Muted>Este template não declara parâmetros.</Muted>;
  }

  return (
    <Stack $gap={3}>
      {parameters.map((parameter) => {
        const label = parameterLabel(parameter);
        const error = errors[parameter.name];
        const value = values[parameter.name];

        if (parameter.type === 'boolean') {
          return (
            <Stack $gap={1} key={parameter.name}>
              <SwitchField
                label={label}
                description={parameter.description ?? undefined}
                checked={value === true}
                onChange={(event) => onChange(parameter.name, event.target.checked)}
              />
              {error && <ErrorText role="alert">{error}</ErrorText>}
            </Stack>
          );
        }

        const id = `template-parameter-${parameter.name}`;
        return (
          <Stack $gap={1} key={parameter.name}>
            <Label htmlFor={id}>
              {label}
              {parameter.required ? ' *' : ''}
            </Label>
            {parameter.description && <Muted>{parameter.description}</Muted>}
            {parameter.type === 'select' ? (
              <Select
                id={id}
                value={typeof value === 'string' ? value : ''}
                aria-required={parameter.required || undefined}
                onChange={(event) => onChange(parameter.name, event.target.value)}
              >
                {!parameter.required && <option value="">Nenhum</option>}
                {(parameter.options ?? []).map((option) => (
                  <option key={option} value={option}>
                    {option}
                  </option>
                ))}
              </Select>
            ) : (
              <Input
                id={id}
                value={typeof value === 'string' ? value : ''}
                aria-required={parameter.required || undefined}
                onChange={(event) => onChange(parameter.name, event.target.value)}
              />
            )}
            {error && <ErrorText role="alert">{error}</ErrorText>}
          </Stack>
        );
      })}
    </Stack>
  );
}

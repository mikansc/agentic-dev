import { useState } from 'react';
import { screen } from '@testing-library/react';
import type { RepoTemplate } from '../../types/api';
import { makeRepoTemplate } from '../../test/factories';
import { renderWithProviders, setupUser } from '../../test/utils';
import { defaultTemplate, isBlankTemplate, TemplateCatalog } from './TemplateCatalog';
function Harness({ templates, initial = null }: { templates: RepoTemplate[]; initial?: string | null }) {
  const [selected, setSelected] = useState<string | null>(initial);
  return <TemplateCatalog templates={templates} selectedId={selected} onSelect={setSelected} />;
}

const CATALOG = [
  makeRepoTemplate({ id: 't-service', name: 'serviço HTTP', description: null, is_builtin: false }),
  makeRepoTemplate({ id: 't-blank', name: 'em branco', description: null, is_builtin: true }),
];

describe('TemplateCatalog', () => {
  it('exposes a listbox with presentational wrappers and one tab stop', () => {
    renderWithProviders(<Harness templates={CATALOG} initial="t-blank" />);

    expect(screen.getByRole('listbox', { name: 'Templates de repositório' })).toBeInTheDocument();
    const options = screen.getAllByRole('option');
    expect(options).toHaveLength(2);
    expect(options[0]?.parentElement).toHaveAttribute('role', 'presentation');
    expect(screen.getByRole('option', { name: /em branco/i })).toHaveAttribute('tabindex', '0');
    expect(screen.getByRole('option', { name: /serviço HTTP/i })).toHaveAttribute('tabindex', '-1');
  });

  it('moves the selection with arrows, Home and End', async () => {
    const user = setupUser();
    renderWithProviders(<Harness templates={CATALOG} initial="t-service" />);
    const service = screen.getByRole('option', { name: /serviço HTTP/i });
    const blank = screen.getByRole('option', { name: /em branco/i });

    service.focus();
    await user.keyboard('{ArrowDown}');
    expect(blank).toHaveFocus();
    expect(blank).toHaveAttribute('aria-selected', 'true');

    await user.keyboard('{Home}');
    expect(service).toHaveFocus();
    expect(service).toHaveAttribute('aria-selected', 'true');

    await user.keyboard('{End}');
    expect(blank).toHaveFocus();
    expect(blank).toHaveAttribute('aria-selected', 'true');

    await user.keyboard('{ArrowUp}');
    expect(service).toHaveAttribute('aria-selected', 'true');
  });

  it('still selects a template on click', async () => {
    const user = setupUser();
    renderWithProviders(<Harness templates={CATALOG} initial="t-blank" />);

    await user.click(screen.getByRole('option', { name: /serviço HTTP/i }));

    expect(screen.getByRole('option', { name: /serviço HTTP/i })).toHaveAttribute('aria-selected', 'true');
    expect(screen.getByRole('option', { name: /em branco/i })).toHaveAttribute('aria-selected', 'false');
  });
});

describe('isBlankTemplate/defaultTemplate', () => {
  it('only treats the built-in template named "em branco" as blank', () => {
    expect(isBlankTemplate(makeRepoTemplate())).toBe(true);
    expect(isBlankTemplate(makeRepoTemplate({ name: ' Em Branco ' }))).toBe(true);
    expect(isBlankTemplate(makeRepoTemplate({ name: 'serviço HTTP', is_builtin: true }))).toBe(false);
    expect(isBlankTemplate(makeRepoTemplate({ name: 'em branco', is_builtin: false }))).toBe(false);
  });

  it('prefers the blank template and falls back to the first item', () => {
    expect(defaultTemplate(CATALOG)?.id).toBe('t-blank');
    const custom = [makeRepoTemplate({ id: 't-service', name: 'serviço HTTP', description: null, is_builtin: false })];
    expect(defaultTemplate(custom)?.id).toBe('t-service');
    expect(defaultTemplate([])).toBeUndefined();
  });
});

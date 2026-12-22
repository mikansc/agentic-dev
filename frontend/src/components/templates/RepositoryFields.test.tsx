import { screen } from '@testing-library/react';
import { makeRepoOptions } from '../../test/factories';
import { renderWithProviders, setupUser } from '../../test/utils';
import { RepositoryFields } from './RepositoryFields';

function renderFields(overrides: Partial<Parameters<typeof RepositoryFields>[0]> = {}) {
  const onRetryOptions = vi.fn();
  renderWithProviders(
    <RepositoryFields
      repoName=""
      projectName=""
      description=""
      gitignore=""
      license=""
      options={undefined}
      optionsError={false}
      optionsRefetching={false}
      onRetryOptions={onRetryOptions}
      onRepoNameChange={() => {}}
      onProjectNameChange={() => {}}
      onDescriptionChange={() => {}}
      onGitignoreChange={() => {}}
      onLicenseChange={() => {}}
      {...overrides}
    />,
  );
  return { onRetryOptions };
}

describe('RepositoryFields', () => {
  it('keeps the GitHub selects disabled until the options arrive', () => {
    renderFields();

    expect(screen.getByLabelText(/\.gitignore/i)).toBeDisabled();
    expect(screen.getByLabelText(/licença/i)).toBeDisabled();
    expect(screen.queryByRole('button', { name: /tentar de novo/i })).not.toBeInTheDocument();
  });

  it('enables the selects and lists the options once they arrive', () => {
    renderFields({ options: makeRepoOptions() });

    expect(screen.getByLabelText(/\.gitignore/i)).toBeEnabled();
    expect(screen.getByLabelText(/licença/i)).toBeEnabled();
    expect(screen.getByRole('option', { name: 'Node' })).toBeInTheDocument();
    expect(screen.getByRole('option', { name: 'MIT License' })).toBeInTheDocument();
  });

  it('offers a manual retry when the options fail', async () => {
    const user = setupUser();
    const { onRetryOptions } = renderFields({ optionsError: true });

    expect(screen.getByText(/não foi possível carregar as opções do github/i)).toBeInTheDocument();
    const retry = screen.getByRole('button', { name: /tentar de novo.*recarregar opções/i });
    expect(retry).toBeEnabled();

    await user.click(retry);
    expect(onRetryOptions).toHaveBeenCalledTimes(1);
  });

  it('disables the retry while the options are refetching', () => {
    renderFields({ optionsError: true, optionsRefetching: true });

    expect(screen.getByRole('button', { name: /tentar de novo.*recarregar opções/i })).toBeDisabled();
  });

  it('explains when the options came from the fallback catalog', () => {
    renderFields({ options: makeRepoOptions({ source: 'fallback' }) });

    expect(screen.getByText(/catálogo de reserva/i)).toBeInTheDocument();
  });

  it('shows the repository name error in place of the hint', () => {
    renderFields({ repoName: 'x', repoNameError: 'Use apenas letras, números, ponto, hífen e sublinhado.' });

    expect(screen.getByRole('alert')).toHaveTextContent(/use apenas letras, números, ponto, hífen e sublinhado/i);
    expect(screen.queryByText('Letras, números, ponto, hífen e sublinhado.')).not.toBeInTheDocument();
  });

  it('shows Rótulo instead of Nome do projeto when destination is existing', async () => {
    const user = setupUser();
    const onAliasChange = vi.fn();
    renderFields({ destination: 'existing', alias: '', onAliasChange });

    expect(screen.queryByLabelText(/nome do projeto/i)).not.toBeInTheDocument();
    const aliasInput = screen.getByLabelText('Rótulo');
    await user.type(aliasInput, 'billing');
    expect(onAliasChange).toHaveBeenCalled();
    expect(screen.getByText(/nome curto para identificar o repositório no projeto/i)).toBeInTheDocument();
  });

  it('shows aliasError in place of the alias hint', () => {
    renderFields({
      destination: 'existing',
      aliasError: 'O rótulo deve ter no máximo 200 caracteres.',
    });

    expect(screen.getByRole('alert')).toHaveTextContent(/máximo 200 caracteres/i);
  });
});

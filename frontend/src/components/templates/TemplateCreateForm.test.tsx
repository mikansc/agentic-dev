import { useState } from 'react';
import { screen, waitFor } from '@testing-library/react';
import { api } from '../../services/api';
import type { RepoTemplate } from '../../types/api';
import { makeGitHubOwnerList, makeRepoOptions, makeRepoTemplate } from '../../test/factories';
import { renderWithProviders, setupUser } from '../../test/utils';
import { TemplateCreateForm } from './TemplateCreateForm';

const TEMPLATE = makeRepoTemplate({
  id: 't-params',
  name: 'serviço HTTP',
  description: null,
  is_builtin: false,
  updated_at: '2026-12-15T00:00:00Z',
  definition: {
    parameters: [
      {
        name: 'service',
        type: 'string',
        label: 'Serviço',
        description: null,
        required: true,
        default: 'api',
        options: null,
      },
    ],
    files: {},
    project_defaults: { default_branch: 'main', worktree_setup_command: null, adr_dir: 'docs/adr' },
  },
});

const REFETCHED: RepoTemplate = {
  ...TEMPLATE,
  updated_at: '2026-12-16T00:00:00Z',
  definition: {
    ...TEMPLATE.definition,
    parameters: [
      {
        name: 'service',
        type: 'string',
        label: 'Serviço',
        description: null,
        required: true,
        default: 'billing',
        options: null,
      },
    ],
  },
};

/** Swaps the catalog for a refetched definition with the same template id. */
function Harness({ initial, updated }: { initial: RepoTemplate; updated: RepoTemplate }) {
  const [templates, setTemplates] = useState([initial]);
  return (
    <>
      <button type="button" onClick={() => setTemplates([updated])}>
        Atualizar catálogo
      </button>
      <TemplateCreateForm templates={templates} owners={makeGitHubOwnerList()} />
    </>
  );
}

function renderForm(initial: RepoTemplate = TEMPLATE, updated: RepoTemplate = REFETCHED) {
  return renderWithProviders(<Harness initial={initial} updated={updated} />, {
    route: '/templates',
    path: '/templates',
  });
}

beforeEach(() => {
  vi.spyOn(api, 'getGitHubRepoOptions').mockResolvedValue(makeRepoOptions());
});

afterEach(() => vi.restoreAllMocks());

describe('TemplateCreateForm parameter defaults', () => {
  it('reapplies the defaults when a refetched definition changes under the same id', async () => {
    const user = setupUser();
    renderForm();

    const service = await screen.findByLabelText(/serviço \*/i);
    expect(service).toHaveValue('api');

    await user.clear(service);
    await user.type(service, 'custom');

    await user.click(screen.getByRole('button', { name: 'Atualizar catálogo' }));

    await waitFor(() => expect(service).toHaveValue('billing'));
  });

  it('keeps the typed value while the definition version does not change', async () => {
    const user = setupUser();
    renderForm(TEMPLATE, { ...TEMPLATE });

    const service = await screen.findByLabelText(/serviço \*/i);
    await user.clear(service);
    await user.type(service, 'custom');

    await user.click(screen.getByRole('button', { name: 'Atualizar catálogo' }));

    expect(service).toHaveValue('custom');
  });
});

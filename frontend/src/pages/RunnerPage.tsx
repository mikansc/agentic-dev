import { useEffect, useState } from 'react';
import { useLocation, useNavigate } from 'react-router';
import { useProjectContext } from '../components/layout/ProjectLayout';
import { RunnerSetup } from '../components/projects/RunnerSetup';
import { useDocumentTitle } from '../hooks/useDocumentTitle';
import { SECTION_LABELS } from '../routes/paths';

export interface RunnerPageState {
  runnerToken?: string;
}

export function RunnerPage() {
  const { project } = useProjectContext();
  const location = useLocation();
  const navigate = useNavigate();
  useDocumentTitle(SECTION_LABELS.runner, project.name);
  // The token of a just-created project arrives in history state (never in the URL) and is shown once.
  const [freshToken] = useState(() => (location.state as RunnerPageState | null)?.runnerToken ?? null);

  useEffect(() => {
    if ((location.state as RunnerPageState | null)?.runnerToken) {
      void navigate(location.pathname, { replace: true, state: null });
    }
  }, [location, navigate]);

  return <RunnerSetup project={project} freshToken={freshToken} />;
}

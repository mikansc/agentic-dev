import { RunnerSetup } from '../components/projects/RunnerSetup';
import { useDocumentTitle } from '../hooks/useDocumentTitle';
import { RUNNER_LABEL } from '../routes/paths';

/** The user's own runner machines (D12), outside any project. */
export function RunnerPage() {
  useDocumentTitle(RUNNER_LABEL);
  return <RunnerSetup />;
}

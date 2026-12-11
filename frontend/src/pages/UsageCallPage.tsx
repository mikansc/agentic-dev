import { useParams } from 'react-router';
import { useProjectContext } from '../components/layout/ProjectContext';
import { UsageCallDetail } from '../components/usage/UsageCallDetail';
import { useDocumentTitle } from '../hooks/useDocumentTitle';
import { USAGE_LABEL } from '../routes/paths';

/** Properties › Consumo › one agent call (registro de chamadas, D7). */
export function UsageCallPage() {
  const { project } = useProjectContext();
  const { callId = '' } = useParams();
  useDocumentTitle(`Chamada · ${USAGE_LABEL}`, project.name);
  return <UsageCallDetail projectId={project.id} callId={callId} />;
}

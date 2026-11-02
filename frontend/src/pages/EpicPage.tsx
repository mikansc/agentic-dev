import { Navigate, useNavigate, useParams } from 'react-router';
import { EpicHeader } from '../components/epic/EpicHeader';
import { EpicReport } from '../components/epic/EpicReport';
import { ProductTab } from '../components/epic/ProductTab';
import { TasksTab } from '../components/epic/TasksTab';
import { TechnicalTab } from '../components/epic/TechnicalTab';
import { useProjectContext } from '../components/layout/ProjectLayout';
import { RouteTabs, TabPanel, tabElementId } from '../components/layout/RouteTabs';
import { useDocumentTitle } from '../hooks/useDocumentTitle';
import { useEpic } from '../hooks/useEpic';
import { EPIC_TAB_LABELS, epicPath, parseEpicTab, projectPath, SECTION_LABELS, type EpicTab } from '../routes/paths';
import { errorMessage } from '../services/api';
import { ErrorText, Muted } from '../styles/ui';

const PANEL = 'epic-panel';
const TABS = Object.keys(EPIC_TAB_LABELS) as EpicTab[];

/** One epic (feature 029): Produto (PRD), Técnico (technical epic) and Tarefas (progress); archived epics show
 * their report. */
export function EpicPage() {
  const { project } = useProjectContext();
  const navigate = useNavigate();
  const { epicId = '', tab: rawTab } = useParams();
  const tab = parseEpicTab(rawTab);
  const epic = useEpic(project.id, epicId);
  useDocumentTitle(epic.data?.title ?? SECTION_LABELS.epics, project.name);

  if (tab === null) return <Navigate replace to={epicPath(project.id, epicId)} />;
  if (epic.isLoading) return <Muted>Carregando épico…</Muted>;
  if (epic.error || !epic.data) return <ErrorText>{errorMessage(epic.error)}</ErrorText>;
  const data = epic.data;
  const onDeleted = () => void navigate(projectPath(project.id, 'epics'));
  if (data.archived_at !== null) return <EpicReport projectId={project.id} epicId={data.id} />;

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
      <EpicHeader epic={data} onDeleted={onDeleted} />
      <RouteTabs
        label="Épico"
        panelId={PANEL}
        active={tab}
        tabs={TABS.map((id) => ({ id, label: EPIC_TAB_LABELS[id], to: epicPath(project.id, data.id, id) }))}
      />
      <TabPanel id={PANEL} aria-labelledby={tabElementId(PANEL, tab)}>
        {tab === 'produto' && <ProductTab key={data.id} epic={data} />}
        {tab === 'tecnico' && <TechnicalTab epic={data} />}
        {tab === 'tarefas' && <TasksTab epic={data} />}
      </TabPanel>
    </div>
  );
}

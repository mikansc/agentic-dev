import { createRoutesFromElements, Navigate, Route, useParams } from 'react-router';
import { RequireAuth } from '../components/auth/RequireAuth';
import { AppShell } from '../components/layout/AppShell';
import { ProjectLayout } from '../components/layout/ProjectLayout';
import { SettingsLayout } from '../components/layout/SettingsLayout';
import { AgentsPage } from '../pages/AgentsPage';
import { BoardEditPage } from '../pages/BoardEditPage';
import { BoardPage } from '../pages/BoardPage';
import { BoardsSettingsPage } from '../pages/BoardsSettingsPage';
import { DiscoverPage } from '../pages/DiscoverPage';
import { EpicPage } from '../pages/EpicPage';
import { EpicsPage } from '../pages/EpicsPage';
import { FinishedPage } from '../pages/FinishedPage';
import { GlobalSettingsPage } from '../pages/GlobalSettingsPage';
import { HomePage } from '../pages/HomePage';
import { IdeaChatPage } from '../pages/IdeaChatPage';
import { IdeaReviewPage } from '../pages/IdeaReviewPage';
import { UsageCallPage } from '../pages/UsageCallPage';
import { LegacyUsageRedirect } from '../pages/LegacyUsageRedirect';
import { LoginPage } from '../pages/LoginPage';
import { ModelsPage } from '../pages/ModelsPage';
import { NotesPage } from '../pages/NotesPage';
import { PipelinesPage } from '../pages/PipelinesPage';
import { RunnerPage } from '../pages/RunnerPage';
import { SettingsPage } from '../pages/SettingsPage';
import { TemplatesPage } from '../pages/TemplatesPage';
import { TokensPage } from '../pages/TokensPage';
import { UsersPage } from '../pages/UsersPage';
import { LEGACY_USAGE_PATH, LOGIN_PATH, NOTES_PATH, projectPath, RUNNER_PATH, TEMPLATES_PATH } from './paths';

/** Remounts the layout (and reconnects the WebSocket) only when the project changes, not per page. */
function ProjectLayoutKeyed() {
  const { projectId } = useParams();
  return <ProjectLayout key={projectId} />;
}

/** Absolute, because a relative target inside the splat route would resolve against the unknown segment. */
function ToBoard() {
  const { projectId = '' } = useParams();
  return <Navigate replace to={projectPath(projectId)} />;
}

/** The route tree, consumed by `createBrowserRouter` (data router) and by the tests' `createMemoryRouter`. */
export const appRoutes = createRoutesFromElements(
  <>
    <Route path={LOGIN_PATH} element={<LoginPage />} />
    <Route
      element={
        <RequireAuth>
          <AppShell />
        </RequireAuth>
      }
    >
      <Route index element={<HomePage />} />
      <Route path="projects/:projectId" element={<ProjectLayoutKeyed />}>
        <Route index element={<ToBoard />} />
        <Route path="board" element={<BoardPage />} />
        <Route path="discover" element={<DiscoverPage />} />
        <Route path="discover/:ideaId" element={<IdeaChatPage />} />
        <Route path="discover/:ideaId/review" element={<IdeaReviewPage />} />
        {/* One route per page with tabs, so switching tabs keeps the page (and unsaved edits) mounted. */}
        <Route path="epics" element={<EpicsPage tab="active" />} />
        <Route path="epics/archive" element={<EpicsPage tab="archive" />} />
        <Route path="epics/:epicId/:tab?" element={<EpicPage />} />
        {/* Finalized (archived) cards of the whole project (UC041), read-only. */}
        <Route path="finished" element={<FinishedPage />} />
        {/* Project properties (feature 026): pages of their own sidebar. Old /pipelines and /agents URLs are not redirected. */}
        <Route path="settings" element={<SettingsPage page="general" />} />
        <Route path="settings/usage" element={<SettingsPage page="usage" />} />
        <Route path="settings/usage/calls/:callId" element={<UsageCallPage />} />
        <Route path="settings/agents" element={<AgentsPage />} />
        <Route path="settings/pipelines/:tab?" element={<PipelinesPage />} />
        <Route path="settings/boards" element={<BoardsSettingsPage />} />
        <Route path="settings/boards/:prefix" element={<BoardEditPage />} />
        <Route path="*" element={<ToBoard />} />
      </Route>
      {/* The user's runner machines (D12): app level. /projects/:id/runner falls through to the board, not redirected. */}
      <Route path={RUNNER_PATH} element={<RunnerPage />} />
      {/* Repository templates (D6): a global page, outside any project, like the runner page. */}
      <Route path={TEMPLATES_PATH} element={<TemplatesPage />} />
      {/* The user's personal notes (epic bc12fa44, D6): app level. */}
      <Route path={NOTES_PATH} element={<NotesPage />} />
      {/* Account settings: sibling of the project layout, with its own sidebar. Unknown pages fall through to "*". */}
      <Route path="settings" element={<SettingsLayout />}>
        <Route index element={<Navigate replace to="globals" />} />
        <Route path="globals" element={<GlobalSettingsPage />} />
        <Route path="models" element={<ModelsPage />} />
        <Route path="tokens" element={<TokensPage />} />
        <Route path="users" element={<UsersPage />} />
      </Route>
      {/* Links to the old global usage page (feature 020) open the usage tab of the project properties. */}
      <Route path={LEGACY_USAGE_PATH} element={<LegacyUsageRedirect />} />
      <Route path="*" element={<Navigate replace to="/" />} />
    </Route>
  </>,
);

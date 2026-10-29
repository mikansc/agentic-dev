import { Navigate, Route, Routes, useParams } from 'react-router';
import { RequireAuth } from '../components/auth/RequireAuth';
import { AppShell } from '../components/layout/AppShell';
import { ProjectLayout } from '../components/layout/ProjectLayout';
import { SettingsLayout } from '../components/layout/SettingsLayout';
import { AgentsPage } from '../pages/AgentsPage';
import { BoardPage } from '../pages/BoardPage';
import { DeliveriesPage } from '../pages/DeliveriesPage';
import { DiscoverPage } from '../pages/DiscoverPage';
import { GlobalSettingsPage } from '../pages/GlobalSettingsPage';
import { HomeRedirect } from '../pages/HomeRedirect';
import { IdeaChatPage } from '../pages/IdeaChatPage';
import { IdeaReviewPage } from '../pages/IdeaReviewPage';
import { LoginPage } from '../pages/LoginPage';
import { PipelinesPage } from '../pages/PipelinesPage';
import { RunnerPage } from '../pages/RunnerPage';
import { SettingsPage } from '../pages/SettingsPage';
import { TokensPage } from '../pages/TokensPage';
import { UsagePage } from '../pages/UsagePage';
import { UsersPage } from '../pages/UsersPage';
import { LOGIN_PATH, projectPath } from './paths';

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

export function AppRoutes() {
  return (
    <Routes>
      <Route path={LOGIN_PATH} element={<LoginPage />} />
      <Route
        element={
          <RequireAuth>
            <AppShell />
          </RequireAuth>
        }
      >
        <Route index element={<HomeRedirect />} />
        <Route path="projects/:projectId" element={<ProjectLayoutKeyed />}>
          <Route index element={<ToBoard />} />
          <Route path="board" element={<BoardPage />} />
          <Route path="discover" element={<DiscoverPage />} />
          <Route path="discover/:ideaId" element={<IdeaChatPage />} />
          <Route path="discover/:ideaId/review" element={<IdeaReviewPage />} />
          {/* One route per page with tabs, so switching tabs keeps the page (and unsaved edits) mounted. */}
          <Route path="deliveries/:tab?" element={<DeliveriesPage />} />
          <Route path="pipelines/:tab?" element={<PipelinesPage />} />
          <Route path="agents" element={<AgentsPage />} />
          <Route path="runner" element={<RunnerPage />} />
          <Route path="settings" element={<SettingsPage />} />
          <Route path="*" element={<ToBoard />} />
        </Route>
        {/* Account settings: sibling of the project layout, with its own sidebar. Unknown pages fall through to "*". */}
        <Route path="settings" element={<SettingsLayout />}>
          <Route index element={<Navigate replace to="globals" />} />
          <Route path="globals" element={<GlobalSettingsPage />} />
          <Route path="tokens" element={<TokensPage />} />
          <Route path="users" element={<UsersPage />} />
        </Route>
        {/* Usage of every project (feature 020); same layout as the settings: the navbar keeps the selected project. */}
        <Route path="usage" element={<SettingsLayout />}>
          <Route index element={<UsagePage />} />
        </Route>
        <Route path="*" element={<Navigate replace to="/" />} />
      </Route>
    </Routes>
  );
}

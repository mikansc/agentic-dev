import { Navigate, Route, Routes, useParams } from 'react-router';
import { RequireAuth } from '../components/auth/RequireAuth';
import { AppShell } from '../components/layout/AppShell';
import { ProjectLayout } from '../components/layout/ProjectLayout';
import { AgentsPage } from '../pages/AgentsPage';
import { BoardPage } from '../pages/BoardPage';
import { DeliveriesPage } from '../pages/DeliveriesPage';
import { GlobalSettingsPage } from '../pages/GlobalSettingsPage';
import { HomeRedirect } from '../pages/HomeRedirect';
import { LoginPage } from '../pages/LoginPage';
import { PipelinesPage } from '../pages/PipelinesPage';
import { RunnerPage } from '../pages/RunnerPage';
import { SettingsPage } from '../pages/SettingsPage';
import { TokensPage } from '../pages/TokensPage';
import { UsersPage } from '../pages/UsersPage';
import { LOGIN_PATH, USERS_PATH, projectPath } from './paths';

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
          {/* One route per page with tabs, so switching tabs keeps the page (and unsaved edits) mounted. */}
          <Route path="deliveries/:tab?" element={<DeliveriesPage />} />
          <Route path="pipelines/:tab?" element={<PipelinesPage />} />
          <Route path="agents" element={<AgentsPage />} />
          <Route path="runner" element={<RunnerPage />} />
          <Route path="settings" element={<SettingsPage />} />
          <Route path="*" element={<ToBoard />} />
        </Route>
        {/* Sibling of the project layout, so no project sidebar is shown. */}
        <Route path="settings" element={<GlobalSettingsPage />} />
        <Route path={USERS_PATH.slice(1)} element={<UsersPage />} />
        <Route path="tokens" element={<TokensPage />} />
        <Route path="*" element={<Navigate replace to="/" />} />
      </Route>
    </Routes>
  );
}

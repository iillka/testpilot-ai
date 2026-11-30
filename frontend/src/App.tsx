import { lazy, Suspense } from 'react'
import { Navigate, Route, Routes } from 'react-router'
import { AppShell } from './components/AppShell'
import { DashboardPage } from './pages/DashboardPage'
import { HistoryPage } from './pages/HistoryPage'
import { ResultsPage } from './pages/ResultsPage'
import { SettingsPage } from './pages/SettingsPage'
import { WorkspacePage } from './pages/WorkspacePage'
import { DEFAULT_ROUTE } from './routes'

const ComponentGallery = import.meta.env.DEV
  ? lazy(() => import('./pages/ComponentGallery').then((m) => ({ default: m.ComponentGallery })))
  : null

export default function App() {
  return (
    <Routes>
      {ComponentGallery && (
        <Route path="/dev/components" element={<Suspense fallback={null}><ComponentGallery /></Suspense>} />
      )}
      <Route
        path="*"
        element={
          <AppShell>
            <Routes>
              <Route path="/dashboard" element={<DashboardPage />} />
              <Route path="/workspace" element={<WorkspacePage />} />
              <Route path="/results" element={<ResultsPage />} />
              <Route path="/history" element={<HistoryPage />} />
              <Route path="/settings" element={<SettingsPage />} />
              <Route path="*" element={<Navigate to={DEFAULT_ROUTE.path} replace />} />
            </Routes>
          </AppShell>
        }
      />
    </Routes>
  )
}

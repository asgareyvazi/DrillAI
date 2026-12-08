/**
 * Route table.
 *
 * The standalone assistant is the first-run product for DrillAI v1. The legacy well-engineering
 * platform routes remain available for review, but the Windows launcher opens the assistant.
 */

import { Component, type ErrorInfo, type ReactNode } from 'react'
import { Navigate, Route, Routes, useLocation, useParams } from 'react-router-dom'
import { AppShell } from './components/layout/AppShell'
import { Button, ErrorState } from './components/common'
import AssistantWorkspace from './pages/assistant/AssistantWorkspace'
import WellList from './pages/wells/WellList'
import MasterDataWorkspace from './pages/master-data/MasterDataWorkspace'
import WellCockpit from './pages/wells/WellCockpit'
import DocumentWorkspace from './pages/wells/DocumentWorkspace'
import OperationsWorkspace from './pages/wells/OperationsWorkspace'
import EngineeringWorkspace from './pages/engineering/EngineeringWorkspace'
import CirculationWorkspace from './pages/engineering/CirculationWorkspace'
import ProgramsProceduresWorkspace from './pages/engineering/ProgramsProceduresWorkspace'
import OptimisationWorkspace from './pages/engineering/OptimisationWorkspace'
import AdvisorWorkspace from './pages/engineering/AdvisorWorkspace'
import ReportsWorkspace from './pages/engineering/ReportsWorkspace'
import DailyReportsWorkspace from './pages/wells/DailyReportsWorkspace'
import SurveysWorkspace from './pages/wells/SurveysWorkspace'
import WorkflowStudio from './pages/workflow/WorkflowStudio'
import RunMonitor from './pages/workflow/RunMonitor'
import LibraryPage from './pages/library/LibraryPage'
import ConnectorsPage from './pages/library/ConnectorsPage'
import PlatformPage from './pages/library/PlatformPage'
import SecuritySettingsPage from './pages/auth/SecuritySettingsPage'
import LoginPage from './pages/auth/LoginPage'
import NotFound from './pages/NotFound'

class PageErrorBoundary extends Component<{ children: ReactNode }, { error: Error | null }> {
  state = { error: null as Error | null }

  static getDerivedStateFromError(error: Error) {
    return { error }
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error('workspace render failed', error, info.componentStack)
  }

  render() {
    if (this.state.error) {
      return (
        <div className="space-y-3 p-4">
          <ErrorState error={this.state.error} />
          <Button onClick={() => this.setState({ error: null })}>Try again</Button>
        </div>
      )
    }
    return this.props.children
  }
}

function WellScoped({ children }: { children: ReactNode }) {
  const { wellId } = useParams<{ wellId: string }>()
  const { pathname } = useLocation()
  return <PageErrorBoundary key={`${wellId}${pathname}`}>{children}</PageErrorBoundary>
}

export function App() {
  return (
    <Routes>
      <Route index element={<Navigate to="/assistant" replace />} />
      <Route
        path="/assistant"
        element={
          <PageErrorBoundary>
            <AssistantWorkspace />
          </PageErrorBoundary>
        }
      />
      <Route element={<AppShell />}>
        <Route
          path="/login"
          element={
            <PageErrorBoundary>
              <LoginPage />
            </PageErrorBoundary>
          }
        />
        <Route
          path="/wells"
          element={
            <PageErrorBoundary>
              <WellList />
            </PageErrorBoundary>
          }
        />
        <Route
          path="/master-data"
          element={
            <PageErrorBoundary>
              <MasterDataWorkspace />
            </PageErrorBoundary>
          }
        />
        <Route path="/wells/:wellId/cockpit" element={<WellScoped><WellCockpit /></WellScoped>} />
        <Route path="/wells/:wellId/documents" element={<WellScoped><DocumentWorkspace /></WellScoped>} />
        <Route path="/wells/:wellId/surveys" element={<WellScoped><SurveysWorkspace /></WellScoped>} />
        <Route path="/wells/:wellId/operations" element={<WellScoped><OperationsWorkspace /></WellScoped>} />
        <Route path="/wells/:wellId/circulation" element={<WellScoped><CirculationWorkspace /></WellScoped>} />
        <Route path="/wells/:wellId/engineering" element={<WellScoped><EngineeringWorkspace /></WellScoped>} />
        <Route path="/wells/:wellId/engineering-products" element={<WellScoped><ProgramsProceduresWorkspace /></WellScoped>} />
        <Route path="/wells/:wellId/optimisation" element={<WellScoped><OptimisationWorkspace /></WellScoped>} />
        <Route path="/wells/:wellId/advisor" element={<WellScoped><AdvisorWorkspace /></WellScoped>} />
        <Route path="/wells/:wellId/reports" element={<WellScoped><ReportsWorkspace /></WellScoped>} />
        <Route path="/wells/:wellId/daily-reports" element={<WellScoped><DailyReportsWorkspace /></WellScoped>} />
        <Route path="/workflows" element={<PageErrorBoundary><WorkflowStudio /></PageErrorBoundary>} />
        <Route path="/runs" element={<PageErrorBoundary><RunMonitor /></PageErrorBoundary>} />
        <Route path="/library" element={<PageErrorBoundary><LibraryPage /></PageErrorBoundary>} />
        <Route path="/connectors" element={<PageErrorBoundary><ConnectorsPage /></PageErrorBoundary>} />
        <Route path="/platform" element={<PageErrorBoundary><PlatformPage /></PageErrorBoundary>} />
        <Route path="/security" element={<PageErrorBoundary><SecuritySettingsPage /></PageErrorBoundary>} />
        <Route path="*" element={<NotFound />} />
      </Route>
    </Routes>
  )
}

export default App

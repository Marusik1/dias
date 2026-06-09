import React, { useEffect, useState } from 'react'
import { NavLink, Route, Routes, useLocation, Navigate, useNavigate } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'

import { apiFetch } from './lib/api'
import { clearAuthToken, getAuthToken } from './lib/auth'
import { useProject } from './lib/useProject'
import { ProjectsPage } from './pages/ProjectsPage'
import { ItemsPage } from './pages/ItemsPage'
import { ProcurementPage } from './pages/ProcurementPage'
import { TasksPage } from './pages/TasksPage'
import { AssignmentsPage } from './pages/AssignmentsPage'
import { ApprovalPage } from './pages/ApprovalPage'
import { ComparePage } from './pages/ComparePage'
import { ConverterPage } from './pages/ConverterPage'
import { LoginPage } from './pages/LoginPage'
import { AccountPage } from './pages/AccountPage'
import { NotificationsBell } from './components/NotificationsBell'
import { ChatWidget } from './components/ChatWidget'

const navLinkClass = ({ isActive }: { isActive: boolean }) =>
  `flex items-center gap-2 rounded-xl px-3 py-2 text-sm font-semibold transition ${
    isActive ? 'bg-amber-50 text-amber-900 border border-amber-200' : 'text-slate-700 hover:bg-slate-100'
  }`

const ProjectSelect: React.FC = () => {
  const { projectId, setProjectId } = useProject()
  const { data } = useQuery({ queryKey: ['projects'], queryFn: () => apiFetch('/projects') })

  const projects = (data || []) as { project_id: string; project_name: string }[]

  return (
    <select
      className="rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm"
      value={projectId || ''}
      onChange={(e) => setProjectId(e.target.value || null)}
    >
      <option value="">{'\u0412\u0441\u0435 \u043f\u0440\u043e\u0435\u043a\u0442\u044b'}</option>
      {projects.map((project) => (
        <option key={project.project_id} value={project.project_id}>
          {project.project_name}
        </option>
      ))}
    </select>
  )
}

const App: React.FC = () => {
  const navigate = useNavigate()
  const location = useLocation()
  const isApproveRoute = location.pathname.startsWith('/approve/')
  const isLoginRoute = location.pathname === '/login'
  const isRootRoute = location.pathname === '/'
  const isPublicRoute = isApproveRoute || isLoginRoute || isRootRoute
  const [authReady, setAuthReady] = useState(false)
  const [currentUser, setCurrentUser] = useState<any>(null)

  useEffect(() => {
    const check = async () => {
      const token = getAuthToken()
      if (!token) {
        setCurrentUser(null)
        setAuthReady(true)
        return
      }
      try {
        const me = await apiFetch('/auth/me')
        setCurrentUser(me?.user || null)
      } catch {
        clearAuthToken()
        setCurrentUser(null)
      } finally {
        setAuthReady(true)
      }
    }
    check()
  }, [])

  const ui = {
    loading: "\u0417\u0430\u0433\u0440\u0443\u0437\u043a\u0430...",
    headerTitle:
      "\u0421\u043f\u0435\u0446\u0438\u0444\u0438\u043a\u0430\u0446\u0438\u0438 / \u0417\u0430\u043a\u0443\u043f\u043a\u0430 / \u0421\u043e\u0433\u043b\u0430\u0441\u043e\u0432\u0430\u043d\u0438\u0435 / \u041a\u041f",
    headerSubtitle:
      "Excel \u043a\u0430\u043a \u0435\u0434\u0438\u043d\u0441\u0442\u0432\u0435\u043d\u043d\u044b\u0439 \u0438\u0441\u0442\u043e\u0447\u043d\u0438\u043a \u0438\u0441\u0442\u0438\u043d\u044b",
    navProjects: "\u041f\u0440\u043e\u0435\u043a\u0442\u044b",
    navBase: "\u0411\u0430\u0437\u0430 \u043d\u043e\u043c\u0435\u043d\u043a\u043b\u0430\u0442\u0443\u0440\u044b",
    navProcurement: "\u0417\u0430\u043a\u0443\u043f\u043a\u0430",
    navTasks: "\u041e\u0442\u0434\u0435\u043b \u0441\u043d\u0430\u0431\u0436\u0435\u043d\u0438\u044f",
    navAssignments: "\u041f\u043e\u0440\u0443\u0447\u0435\u043d\u0438\u044f (\u043f\u0440\u043e\u0447\u0438\u0435)",
    navCompare: "\u0421\u0440\u0430\u0432\u043d\u0435\u043d\u0438\u0435",
    navConverter: "\u041a\u043e\u043d\u0432\u0435\u0440\u0442\u0435\u0440",
    navAccount: "\u0410\u043a\u043a\u0430\u0443\u043d\u0442",
    navLogout: "\u0412\u044b\u0439\u0442\u0438",
    sidebarTitle: "\u0414\u0438\u0430\u0441\u0441",
    sidebarSectionMain: "\u0420\u0430\u0437\u0434\u0435\u043b\u044b",
    sidebarSectionSecondary: "\u0423\u043f\u0440\u0430\u0432\u043b\u0435\u043d\u0438\u0435",
    projectLabel: "\u041f\u0440\u043e\u0435\u043a\u0442",
  };

  const handleLogout = async () => {
    try {
      await apiFetch('/auth/logout', { method: 'POST' })
    } catch {
      // ignore network errors on logout
    } finally {
      clearAuthToken()
      sessionStorage.removeItem('admin_password')
      localStorage.removeItem('admin_password')
      setCurrentUser(null)
      navigate('/login', { replace: true })
    }
  }

  if (!authReady) {
    return <div className="p-6 text-sm text-slate-500">{ui.loading}</div>;
  }

  if (!getAuthToken() && !isPublicRoute) {
    return <Navigate to="/login" replace />
  }

  return (
    <div className="min-h-screen bg-slate-50 px-3 py-6 sm:px-6 sm:py-8">
      <div className="flex w-full max-w-none gap-6">
        {!isPublicRoute && (
          <aside className="sticky top-6 h-[calc(100vh-3rem)] w-64 shrink-0 rounded-2xl border border-slate-200 bg-white p-4">
            <div className="mb-6 text-sm font-semibold tracking-wide text-slate-700">{ui.sidebarTitle}</div>
            <div className="mb-3 text-[11px] font-semibold uppercase tracking-widest text-slate-400">
              {ui.sidebarSectionMain}
            </div>
            <nav className="flex flex-col gap-1">
              <NavLink to="/projects" className={navLinkClass}>{ui.navProjects}</NavLink>
              <NavLink to="/base" className={navLinkClass}>{ui.navBase}</NavLink>
              <NavLink to="/procurement" className={navLinkClass}>{ui.navProcurement}</NavLink>
              <NavLink to="/tasks" className={navLinkClass}>{ui.navTasks}</NavLink>
              <NavLink to="/assignments" className={navLinkClass}>{ui.navAssignments}</NavLink>
              <NavLink to="/compare" className={navLinkClass}>{ui.navCompare}</NavLink>
              <NavLink to="/converter" className={navLinkClass}>{ui.navConverter}</NavLink>
            </nav>
            <div className="my-6 h-px bg-slate-200" />
            <div className="mb-3 text-[11px] font-semibold uppercase tracking-widest text-slate-400">
              {ui.sidebarSectionSecondary}
            </div>
            <nav className="flex flex-col gap-1">
              <NavLink to="/account" className={navLinkClass}>{ui.navAccount}</NavLink>
              <button
                type="button"
                onClick={handleLogout}
                className="flex items-center gap-2 rounded-xl px-3 py-2 text-left text-sm font-semibold text-slate-700 transition hover:bg-slate-100"
              >
                {ui.navLogout}
              </button>
            </nav>
          </aside>
        )}

        <div className="flex min-w-0 flex-1 flex-col gap-6">
          {!isPublicRoute && (
            <div className="sticky top-6 z-10 rounded-2xl border border-slate-200 bg-white px-5 py-4">
              <div className="flex flex-wrap items-start justify-between gap-4">
                <div>
                  <div className="text-xs uppercase tracking-widest text-slate-400">{ui.headerTitle}</div>
                  <div className="text-sm text-slate-500">{ui.headerSubtitle}</div>
                </div>
                <div className="flex items-center gap-2">
                  <NotificationsBell />
                  <span className="text-xs uppercase tracking-widest text-slate-500">{ui.projectLabel}</span>
                  <ProjectSelect />
                </div>
              </div>
            </div>
          )}

          <Routes>
            <Route path="/login" element={<LoginPage />} />
            <Route path="/invite/:token" element={<Navigate to="/login" replace />} />
            <Route path="/" element={<LoginPage />} />
            <Route path="/projects" element={<ProjectsPage />} />
            <Route path="/base" element={<ItemsPage />} />
            <Route path="/procurement" element={<ProcurementPage />} />
            <Route path="/tasks" element={<TasksPage />} />
            <Route path="/assignments" element={<AssignmentsPage />} />
            <Route path="/compare" element={<ComparePage />} />
            <Route path="/converter" element={<ConverterPage />} />
            <Route path="/approve/:token" element={<ApprovalPage />} />
            <Route path="/account" element={<AccountPage />} />
          </Routes>
        </div>
      </div>
      {!isPublicRoute && <ChatWidget />}
    </div>
  )
}

export default App

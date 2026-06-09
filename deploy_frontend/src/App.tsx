import React, { useEffect, useState } from 'react'
import { NavLink, Route, Routes, useLocation } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'

import { apiFetch } from './lib/api'
import { useProject } from './lib/useProject'
import { Modal } from './components/Modal'
import { Input } from './components/Input'
import { Button } from './components/Button'
import { ProjectsPage } from './pages/ProjectsPage'
import { ItemsPage } from './pages/ItemsPage'
import { ProcurementPage } from './pages/ProcurementPage'
import { TasksPage } from './pages/TasksPage'
import { ApprovalPage } from './pages/ApprovalPage'
import { ComparePage } from './pages/ComparePage'
import { ConverterPage } from './pages/ConverterPage'
import { useToast } from './lib/useToast'

const navLinkClass = ({ isActive }: { isActive: boolean }) =>
  `rounded-full px-4 py-2 text-sm font-semibold transition ${
    isActive ? 'bg-ink text-white' : 'bg-white text-ink border border-slate-200'
  }`

const AdminGate: React.FC<{ allow: boolean; onSuccess: () => void }> = ({ allow, onSuccess }) => {
  const [password, setPassword] = useState('')
  const [open, setOpen] = useState(!allow)
  const { push } = useToast()

  useEffect(() => setOpen(!allow), [allow])

  const handleCheck = async () => {
    try {
      sessionStorage.setItem('admin_password', password)
      localStorage.removeItem('admin_password')
      await apiFetch('/admin/check', {}, true)
      sessionStorage.setItem('admin_ok', '1')
      localStorage.removeItem('admin_ok')
      setOpen(false)
      onSuccess()
      push('Админ доступ активирован', 'success')
    } catch (err: any) {
      push(err.message || 'Неверный пароль', 'error')
    }
  }

  return (
    <Modal open={open}>
      <div className="space-y-4">
        <h2 className="text-xl font-semibold">Введите пароль администратора</h2>
        <Input
          type="password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          placeholder="ADMIN_PASSWORD"
        />
        <Button onClick={handleCheck} className="w-full">
          Войти
        </Button>
        <p className="text-xs text-slate-500">
          Для просмотра страниц согласования пароль не требуется.
        </p>
      </div>
    </Modal>
  )
}

const ProjectSelect: React.FC = () => {
  const { projectId, setProjectId } = useProject()
  const { data } = useQuery({ queryKey: ['projects'], queryFn: () => apiFetch('/projects') })

  const projects = (data || []) as { project_id: string; project_name: string }[]

  return (
    <div className="flex items-center gap-2">
      <span className="text-xs uppercase tracking-widest text-slate-500">Проект</span>
      <select
        className="rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm"
        value={projectId || ''}
        onChange={(e) => setProjectId(e.target.value || null)}
      >
        <option value="">Выберите</option>
        {projects.map((project) => (
          <option key={project.project_id} value={project.project_id}>
            {project.project_name}
          </option>
        ))}
      </select>
    </div>
  )
}

const App: React.FC = () => {
  const location = useLocation()
  const isApproveRoute = location.pathname.startsWith('/approve/')
  const [adminAllowed, setAdminAllowed] = useState(() => sessionStorage.getItem('admin_ok') === '1')

  useEffect(() => {
    sessionStorage.removeItem('admin_ok')
    sessionStorage.removeItem('admin_password')
    localStorage.removeItem('admin_ok')
    localStorage.removeItem('admin_password')
    setAdminAllowed(false)
  }, [])

  useEffect(() => {
    const handler = () => setAdminAllowed(sessionStorage.getItem('admin_ok') === '1')
    window.addEventListener('storage', handler)
    return () => window.removeEventListener('storage', handler)
  }, [])

  return (
    <div className="min-h-screen px-4 py-6 sm:px-6 sm:py-8">
      {!isApproveRoute && <AdminGate allow={adminAllowed} onSuccess={() => setAdminAllowed(true)} />}
      <div className="mx-auto flex max-w-6xl flex-col gap-8">
        {!isApproveRoute && (
          <header className="glass grid-card flex flex-wrap items-center justify-between gap-4 px-4 py-4 sm:px-6">
            <div>
              <h1 className="text-xl font-semibold">Спецификации → Закупка → Согласование → КП</h1>
              <p className="text-sm text-slate-500">Excel как единственный источник истины</p>
            </div>
            <ProjectSelect />
            <nav className="flex w-full flex-nowrap gap-2 overflow-x-auto whitespace-nowrap sm:w-auto sm:flex-wrap">
              <NavLink to="/" className={navLinkClass}>
                Проекты
              </NavLink>
              <NavLink to="/base" className={navLinkClass}>
                База
              </NavLink>
              <NavLink to="/procurement" className={navLinkClass}>
                Закупка
              </NavLink>
              <NavLink to="/tasks" className={navLinkClass}>
                Tasks
              </NavLink>
              <NavLink to="/compare" className={navLinkClass}>
                {'\u0421\u0440\u0430\u0432\u043d\u0435\u043d\u0438\u0435'}
              </NavLink>
              <NavLink to="/converter" className={navLinkClass}>
                {'\u041a\u043e\u043d\u0432\u0435\u0440\u0442\u0435\u0440'}
              </NavLink>
            </nav>
          </header>
        )}

        <Routes>
          <Route path="/" element={<ProjectsPage />} />
          <Route path="/base" element={<ItemsPage />} />
          <Route path="/procurement" element={<ProcurementPage />} />
          <Route path="/tasks" element={<TasksPage />} />
          <Route path="/compare" element={<ComparePage />} />
          <Route path="/converter" element={<ConverterPage />} />
          <Route path="/approve/:token" element={<ApprovalPage />} />
        </Routes>
      </div>
    </div>
  )
}

export default App

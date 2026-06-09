import React, { createContext, useContext, useMemo, useState } from 'react'

export type Project = {
  project_id: string
  project_name: string
  created_at: string
  approval_status?: string
}

type ProjectContextType = {
  projectId: string | null
  setProjectId: (id: string | null) => void
}

const ProjectContext = createContext<ProjectContextType | null>(null)

export const ProjectProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [projectId, setProjectIdState] = useState<string | null>(() =>
    localStorage.getItem('project_id')
  )

  const setProjectId = (id: string | null) => {
    setProjectIdState(id)
    if (id) localStorage.setItem('project_id', id)
    else localStorage.removeItem('project_id')
  }

  const value = useMemo(() => ({ projectId, setProjectId }), [projectId])

  return <ProjectContext.Provider value={value}>{children}</ProjectContext.Provider>
}

export function useProject() {
  const ctx = useContext(ProjectContext)
  if (!ctx) throw new Error('ProjectProvider missing')
  return ctx
}

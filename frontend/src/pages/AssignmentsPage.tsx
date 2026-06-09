import React, { useEffect, useMemo, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { apiFetch } from '../lib/api'
import { Button } from '../components/Button'
import { Input } from '../components/Input'
import { Tabs } from '../components/Tabs'
import { Skeleton } from '../components/Skeleton'
import { Badge } from '../components/Badge'
import { useToast } from '../lib/useToast'

type UserRow = {
  id: string
  full_name: string
  phone?: string
  role?: string
  username?: string
}

type AssignmentRow = {
  assignment_id: string
  assigned_by_id: string
  assigned_by_name: string
  assignee_id: string
  assignee_name: string
  due_date?: string
  priority?: string
  description?: string
  attachment_name?: string
  attachment_url?: string
  status?: string
  created_at?: string
  completed_at?: string
  completed_by_name?: string
  result_note?: string
  result_worked_minutes?: number | null
  result_file_name?: string
  result_file_url?: string
}

type AssignmentUpdateState = {
  note: string
  hours: string
  minutes: string
  file: File | null
}

const priorityOptions = ['Критичный', 'Высокий', 'Средний', 'Низкий']

const IconOpen: React.FC = () => (
  <svg viewBox="0 0 20 20" aria-hidden="true" className="h-3.5 w-3.5">
    <path
      d="M12 3h5v5m0-5L9 11m-5 6h12a2 2 0 0 0 2-2V9"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.6"
      strokeLinecap="round"
      strokeLinejoin="round"
    />
  </svg>
)

const IconDownload: React.FC = () => (
  <svg viewBox="0 0 20 20" aria-hidden="true" className="h-3.5 w-3.5">
    <path
      d="M10 3v9m0 0 3.5-3.5M10 12 6.5 8.5M4 16h12"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.6"
      strokeLinecap="round"
      strokeLinejoin="round"
    />
  </svg>
)

const ActionButton: React.FC<{ onClick: () => void; label: string; icon: React.ReactNode }> = ({
  onClick,
  label,
  icon,
}) => (
  <button
    type="button"
    onClick={onClick}
    className="inline-flex items-center gap-1 rounded-full border border-slate-200 bg-white px-3 py-1 text-[11px] font-semibold text-slate-600 transition hover:bg-slate-100"
  >
    {icon}
    {label}
  </button>
)

const parseLocalDate = (value?: string) => {
  if (!value) return null
  const parts = value.split('-').map((part) => Number(part))
  if (parts.length !== 3 || parts.some((p) => Number.isNaN(p))) return null
  const [year, month, day] = parts
  if (!year || !month || !day) return null
  return new Date(year, month - 1, day)
}

const formatDate = (value?: string) => {
  if (!value) return '—'
  const parsed = parseLocalDate(value)
  if (!parsed) {
    const dt = new Date(value)
    if (Number.isNaN(dt.getTime())) return value
    return dt.toLocaleDateString('ru-RU')
  }
  return parsed.toLocaleDateString('ru-RU')
}

const formatDateTime = (value?: string) => {
  if (!value) return '—'
  const dt = new Date(value)
  if (Number.isNaN(dt.getTime())) return value
  return dt.toLocaleString('ru-RU')
}

const formatWorked = (minutes?: number | null) => {
  if (minutes === null || minutes === undefined) return '—'
  const safeMinutes = Math.max(0, minutes)
  const hours = Math.floor(safeMinutes / 60)
  const rest = safeMinutes % 60
  return `${hours} ч ${rest} мин`
}

const getDeadlineInfo = (value?: string) => {
  if (!value) return { label: '', isOverdue: false }
  let deadline: Date | null = null
  const dateOnly = /^\d{4}-\d{2}-\d{2}$/.test(value)
  if (dateOnly) {
    const parsed = parseLocalDate(value)
    if (parsed) {
      deadline = new Date(parsed.getFullYear(), parsed.getMonth(), parsed.getDate(), 23, 59, 59)
    }
  } else {
    const parsed = new Date(value)
    if (!Number.isNaN(parsed.getTime())) {
      deadline = parsed
    } else {
      const fallback = parseLocalDate(value)
      if (fallback) {
        deadline = new Date(fallback.getFullYear(), fallback.getMonth(), fallback.getDate(), 23, 59, 59)
      }
    }
  }
  if (!deadline) return { label: '', isOverdue: false }

  const now = new Date()
  const diffMs = deadline.getTime() - now.getTime()
  const isOverdue = diffMs < 0
  const absMs = Math.abs(diffMs)
  const dayMs = 24 * 60 * 60 * 1000
  const hourMs = 60 * 60 * 1000
  const minMs = 60 * 1000
  let label = ''

  if (absMs >= dayMs) {
    const days = Math.ceil(absMs / dayMs)
    label = `${isOverdue ? 'Просрочено' : 'Осталось'}: ${days} дн.`
  } else {
    const hours = Math.floor(absMs / hourMs)
    const minutes = Math.floor((absMs % hourMs) / minMs)
    if (hours <= 0 && minutes <= 0) {
      label = `${isOverdue ? 'Просрочено' : 'Осталось'}: менее 1 мин`
    } else {
      label = `${isOverdue ? 'Просрочено' : 'Осталось'}: ${hours} ч ${minutes} мин`
    }
  }

  return { label, isOverdue }
}

export const AssignmentsPage: React.FC = () => {
  const { push } = useToast()
  const queryClient = useQueryClient()
  const [activeTab, setActiveTab] = useState<'assign' | 'mine'>('assign')
  const [assignedById, setAssignedById] = useState('')
  const [assigneeId, setAssigneeId] = useState('')
  const [dueDate, setDueDate] = useState('')
  const [priority, setPriority] = useState('Средний')
  const [description, setDescription] = useState('')
  const [file, setFile] = useState<File | null>(null)
  const [fileResetKey, setFileResetKey] = useState(0)
  const [updates, setUpdates] = useState<Record<string, AssignmentUpdateState>>({})
  const [completingId, setCompletingId] = useState<string | null>(null)
  const [deletingId, setDeletingId] = useState<string | null>(null)
  const [filterAssignedById, setFilterAssignedById] = useState('')
  const [filterAssigneeId, setFilterAssigneeId] = useState('')

  const ui = {
    title: 'Поручения (прочие)',
    subtitle: 'Назначение и контроль поручений',
    tabs: {
      assign: 'Назначить поручение',
      mine: 'Мои поручения',
    },
    fields: {
      assignedBy: 'Кто поручает задачу',
      assignee: 'Кому поручается задача',
      dueDate: 'Дедлайн поручения',
      priority: 'Срочность',
      description: 'Описание задачи',
      attachment: 'Документ',
      status: 'Статус',
      createdAt: 'Создано',
      completedAt: 'Выполнено',
      completedBy: 'Выполнил',
      worked: 'Отработано',
      note: 'Примечание исполнителя',
      resultFile: 'Файл исполнителя',
    },
    create: 'Создать поручение',
    creating: 'Создание...',
    created: 'Поручение создано',
    complete: 'Выполнить',
    completing: 'Выполнение...',
    completed: 'Поручение выполнено',
    emptyMine: 'Поручений нет',
    emptyCreated: 'Поручений пока нет',
    download: 'Скачать',
    open: 'Открыть',
    noFile: 'Файл не прикреплен',
    timeRequired: 'Укажите отработанное время',
    fieldsRequired: 'Заполните обязательные поля',
    delete: 'Удалить поручение',
    deleting: 'Удаление...',
    deleted: 'Поручение удалено',
    confirmDelete: 'Удалить поручение?',
  }

  const { data: usersData } = useQuery({
    queryKey: ['users'],
    queryFn: () => apiFetch('/reference/users'),
  })
  const users = (usersData || []) as UserRow[]

  const { data: meData } = useQuery({
    queryKey: ['me'],
    queryFn: () => apiFetch('/auth/me'),
  })
  const currentUser = (meData as any)?.user || null

  useEffect(() => {
    if (currentUser?.user_id && !assignedById) {
      setAssignedById(currentUser.user_id)
    }
  }, [currentUser, assignedById])

  const createdQuery = useQuery({
    queryKey: ['assignments', 'created', currentUser?.user_id],
    queryFn: () => apiFetch('/assignments?scope=created'),
    enabled: Boolean(currentUser),
  })

  const mineQuery = useQuery({
    queryKey: ['assignments', 'assigned'],
    queryFn: () => apiFetch('/assignments?scope=assigned'),
    enabled: Boolean(currentUser),
  })

  const createdAssignments = (createdQuery.data || []) as AssignmentRow[]
  const myAssignments = (mineQuery.data || []) as AssignmentRow[]

  const createdSorted = useMemo(() => {
    return [...createdAssignments].sort((a, b) => (b.created_at || '').localeCompare(a.created_at || ''))
  }, [createdAssignments])

  const createdFiltered = useMemo(() => {
    return createdSorted.filter((assignment) => {
      if (filterAssignedById && assignment.assigned_by_id !== filterAssignedById) return false
      if (filterAssigneeId && assignment.assignee_id !== filterAssigneeId) return false
      return true
    })
  }, [createdSorted, filterAssignedById, filterAssigneeId])

  const mineFiltered = useMemo(() => {
    return myAssignments.filter((assignment) => {
      if (filterAssignedById && assignment.assigned_by_id !== filterAssignedById) return false
      if (filterAssigneeId && assignment.assignee_id !== filterAssigneeId) return false
      return true
    })
  }, [myAssignments, filterAssignedById, filterAssigneeId])

  const createdEmpty = !createdQuery.isLoading && createdFiltered.length === 0
  const mineEmpty = !mineQuery.isLoading && mineFiltered.length === 0

  const updateState = (assignmentId: string, patch: Partial<AssignmentUpdateState>) => {
    setUpdates((prev) => {
      const current = prev[assignmentId] || { note: '', hours: '', minutes: '', file: null }
      return { ...prev, [assignmentId]: { ...current, ...patch } }
    })
  }

    const createMutation = useMutation({
      mutationFn: async () => {
      if (!assignedById || !assigneeId || !dueDate || !priority || !description.trim()) {
        throw new Error(ui.fieldsRequired)
      }
      const form = new FormData()
      form.append('assigned_by_id', assignedById)
      form.append('assignee_id', assigneeId)
      form.append('due_date', dueDate)
      form.append('priority', priority)
      form.append('description', description.trim())
      if (file) form.append('file', file)
      return apiFetch('/assignments', { method: 'POST', body: form })
      },
      onSuccess: () => {
        queryClient.invalidateQueries({ queryKey: ['assignments'] })
        queryClient.invalidateQueries({ queryKey: ['notifications'] })
        setAssigneeId('')
        setDueDate('')
        setPriority('Средний')
        setDescription('')
        setFile(null)
        setFileResetKey((k) => k + 1)
        push(ui.created, 'success')
      },
    onError: (err: any) => {
      push(err.message || 'Ошибка', 'error')
    },
  })

  const completeMutation = useMutation({
    mutationFn: async ({
      assignmentId,
      state,
    }: {
      assignmentId: string
      state: AssignmentUpdateState
    }) => {
      const hasTime = Boolean(state.hours.trim()) || Boolean(state.minutes.trim())
      if (!hasTime) {
        throw new Error(ui.timeRequired)
      }
      const form = new FormData()
      form.append('result_note', state.note || '')
      form.append('worked_hours', state.hours || '')
      form.append('worked_minutes', state.minutes || '')
      if (state.file) form.append('file', state.file)
      return apiFetch(`/assignments/${assignmentId}/complete`, { method: 'POST', body: form })
    },
      onSuccess: () => {
        queryClient.invalidateQueries({ queryKey: ['assignments'] })
        queryClient.invalidateQueries({ queryKey: ['notifications'] })
        setCompletingId(null)
        push(ui.completed, 'success')
      },
    onError: (err: any) => {
      setCompletingId(null)
      push(err.message || 'Ошибка', 'error')
    },
  })

  const deleteMutation = useMutation({
    mutationFn: async (assignmentId: string) =>
      apiFetch(`/assignments/${assignmentId}`, { method: 'DELETE' }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['assignments'] })
      setDeletingId(null)
      push(ui.deleted, 'success')
    },
    onError: (err: any) => {
      setDeletingId(null)
      push(err.message || 'Ошибка', 'error')
    },
  })

  const handleOpen = async (url?: string) => {
    if (!url) return
    try {
      const response = (await apiFetch(url)) as Response
      const blob = await response.blob()
      const objectUrl = URL.createObjectURL(blob)
      const win = window.open(objectUrl, '_blank', 'noopener,noreferrer')
      if (!win) {
        const link = document.createElement('a')
        link.href = objectUrl
        link.target = '_blank'
        document.body.appendChild(link)
        link.click()
        link.remove()
      }
      setTimeout(() => URL.revokeObjectURL(objectUrl), 10000)
    } catch (err: any) {
      push(err.message || 'Ошибка', 'error')
    }
  }

  const handleDownload = async (url?: string, fallbackName?: string) => {
    if (!url) return
    try {
      const response = (await apiFetch(url)) as Response
      const blob = await response.blob()
      const disposition = response.headers.get('content-disposition') || ''
      const match = disposition.match(/filename="?([^"]+)"?/)
      const filename = match?.[1] || fallbackName || 'file'
      const link = document.createElement('a')
      const objectUrl = URL.createObjectURL(blob)
      link.href = objectUrl
      link.download = filename
      document.body.appendChild(link)
      link.click()
      link.remove()
      setTimeout(() => URL.revokeObjectURL(objectUrl), 500)
    } catch (err: any) {
      push(err.message || 'Ошибка', 'error')
    }
  }

  return (
    <section className="glass grid-card p-6">
      <div className="mb-4">
        <h2 className="text-lg font-semibold">{ui.title}</h2>
        <p className="text-sm text-slate-500">{ui.subtitle}</p>
      </div>

      <Tabs
        tabs={[
          { id: 'assign', label: ui.tabs.assign },
          { id: 'mine', label: ui.tabs.mine },
        ]}
        active={activeTab}
        onChange={(id) => setActiveTab(id as 'assign' | 'mine')}
      />

      {activeTab === 'assign' ? (
        <div className="mt-6 space-y-6">
          <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-soft">
            <div className="grid gap-4 md:grid-cols-2">
              <div>
                <label className="text-xs font-semibold text-slate-500">{ui.fields.assignedBy}</label>
                <select
                  className="mt-2 w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm"
                  value={assignedById}
                  onChange={(e) => setAssignedById(e.target.value)}
                >
                  <option value="">Выберите</option>
                  {users.map((user) => (
                    <option key={user.id} value={user.id}>
                      {user.full_name}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="text-xs font-semibold text-slate-500">{ui.fields.assignee}</label>
                <select
                  className="mt-2 w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm"
                  value={assigneeId}
                  onChange={(e) => setAssigneeId(e.target.value)}
                >
                  <option value="">Выберите</option>
                  {users.map((user) => (
                    <option key={user.id} value={user.id}>
                      {user.full_name}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="text-xs font-semibold text-slate-500">{ui.fields.dueDate}</label>
                <Input
                  type="date"
                  value={dueDate}
                  onChange={(e) => setDueDate(e.target.value)}
                  className="mt-2"
                />
              </div>
              <div>
                <label className="text-xs font-semibold text-slate-500">{ui.fields.priority}</label>
                <select
                  className="mt-2 w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm"
                  value={priority}
                  onChange={(e) => setPriority(e.target.value)}
                >
                  {priorityOptions.map((option) => (
                    <option key={option} value={option}>
                      {option}
                    </option>
                  ))}
                </select>
              </div>
              <div className="md:col-span-2">
                <label className="text-xs font-semibold text-slate-500">{ui.fields.description}</label>
                <textarea
                  className="mt-2 w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm shadow-inset focus:border-slate-400 focus:outline-none"
                  rows={4}
                  value={description}
                  onChange={(e) => setDescription(e.target.value)}
                />
              </div>
              <div className="md:col-span-2">
                <label className="text-xs font-semibold text-slate-500">{ui.fields.attachment}</label>
                <input
                  key={fileResetKey}
                  type="file"
                  className="mt-2 block w-full text-sm text-slate-500"
                  onChange={(e) => setFile(e.target.files?.[0] || null)}
                />
              </div>
            </div>
            <div className="mt-4">
              <Button
                tone="accent"
                onClick={() => createMutation.mutate()}
                disabled={createMutation.isPending}
              >
                {createMutation.isPending ? ui.creating : ui.create}
              </Button>
            </div>
          </div>

          <div>
            <div className="mb-3 text-sm font-semibold text-slate-700">Поручения, которые вы поручили</div>
            <div className="mb-3 grid gap-3 md:grid-cols-2">
              <div>
                <label className="text-xs font-semibold text-slate-500">{'\u041f\u043e\u0440\u0443\u0447\u0438\u0442\u0435\u043b\u044c'}</label>
                <select
                  className="mt-2 w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm"
                  value={filterAssignedById}
                  onChange={(e) => setFilterAssignedById(e.target.value)}
                >
                  <option value="">{'\u0412\u0441\u0435'}</option>
                  {users.map((user) => (
                    <option key={user.id} value={user.id}>
                      {user.full_name}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="text-xs font-semibold text-slate-500">{'\u0418\u0441\u043f\u043e\u043b\u043d\u0438\u0442\u0435\u043b\u044c'}</label>
                <select
                  className="mt-2 w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm"
                  value={filterAssigneeId}
                  onChange={(e) => setFilterAssigneeId(e.target.value)}
                >
                  <option value="">{'\u0412\u0441\u0435'}</option>
                  {users.map((user) => (
                    <option key={user.id} value={user.id}>
                      {user.full_name}
                    </option>
                  ))}
                </select>
              </div>
            </div>
            {createdQuery.isLoading ? (
              <div className="space-y-2">
                <Skeleton className="h-12" />
                <Skeleton className="h-12" />
              </div>
            ) : createdEmpty ? (
              <div className="rounded-2xl border border-dashed border-slate-300 p-6 text-center text-slate-500">
                {ui.emptyCreated}
              </div>
            ) : (
              <div className="rounded-2xl border border-slate-200 bg-white p-3">
                <div className="max-h-[520px] overflow-auto">
                  <table className="w-full text-sm">
                    <thead className="text-xs text-slate-500">
                      <tr>
                        <th className="py-2 text-left">{'\u041e\u043f\u0438\u0441\u0430\u043d\u0438\u0435'}</th>
                        <th className="py-2 text-left">{'\u041f\u043e\u0440\u0443\u0447\u0438\u0442\u0435\u043b\u044c'}</th>
                        <th className="py-2 text-left">{'\u0418\u0441\u043f\u043e\u043b\u043d\u0438\u0442\u0435\u043b\u044c'}</th>
                        <th className="py-2 text-left">{'\u041f\u0440\u0438\u043e\u0440\u0438\u0442\u0435\u0442'}</th>
                        <th className="py-2 text-left">{'\u0414\u0435\u0434\u043b\u0430\u0439\u043d'}</th>
                        <th className="py-2 text-left">{'\u0421\u0442\u0430\u0442\u0443\u0441'}</th>
                        <th className="py-2 text-left">{'\u0421\u043e\u0437\u0434\u0430\u043d\u043e'}</th>
                        <th className="py-2 text-left">{'\u0424\u0430\u0439\u043b'}</th>
                        <th className="py-2 text-left">{'\u0414\u0435\u0439\u0441\u0442\u0432\u0438\u044f'}</th>
                      </tr>
                    </thead>
                    <tbody>
                      {createdFiltered.map((assignment) => {
                        const isDone = assignment.status === 'Done' || Boolean(assignment.completed_at)
                        return (
                          <tr key={assignment.assignment_id} className="border-t">
                            <td className="py-2 font-medium">{assignment.description || '\u041f\u043e\u0440\u0443\u0447\u0435\u043d\u0438\u0435'}</td>
                            <td className="py-2">{assignment.assigned_by_name || '�'}</td>
                            <td className="py-2">{assignment.assignee_name || '�'}</td>
                            <td className="py-2">{assignment.priority || '�'}</td>
                            <td className="py-2">{formatDate(assignment.due_date)}</td>
                            <td className="py-2">
                              <Badge tone={isDone ? 'success' : 'warning'}>
                                {isDone ? '\u0412\u044b\u043f\u043e\u043b\u043d\u0435\u043d\u043e' : '\u0412 \u0440\u0430\u0431\u043e\u0442\u0435'}
                              </Badge>
                            </td>
                            <td className="py-2">{formatDateTime(assignment.created_at)}</td>
                            <td className="py-2">
                              {assignment.attachment_url ? (
                                <div className="flex flex-wrap items-center gap-2">
                                  <span className="text-xs text-slate-500">{assignment.attachment_name || 'file'}</span>
                                  <ActionButton
                                    label={ui.open}
                                    icon={<IconOpen />}
                                    onClick={() => handleOpen(assignment.attachment_url)}
                                  />
                                  <ActionButton
                                    label={ui.download}
                                    icon={<IconDownload />}
                                    onClick={() => handleDownload(assignment.attachment_url, assignment.attachment_name || 'file')}
                                  />
                                </div>
                              ) : (
                                <span className="text-slate-400">{ui.noFile}</span>
                              )}
                            </td>
                            <td className="py-2">
                              <Button
                                tone="ghost"
                                className="text-rose-600 hover:text-rose-700"
                                onClick={() => {
                                  if (!window.confirm(ui.confirmDelete)) return
                                  setDeletingId(assignment.assignment_id)
                                  deleteMutation.mutate(assignment.assignment_id)
                                }}
                                disabled={deleteMutation.isPending && deletingId === assignment.assignment_id}
                              >
                                {deleteMutation.isPending && deletingId === assignment.assignment_id ? ui.deleting : ui.delete}
                              </Button>
                            </td>
                          </tr>
                        )
                      })}
                    </tbody>
                  </table>
                </div>
              </div>
            )}
          </div>
        </div>
      ) : (
        <div className="mt-6">
          <div className="mb-3 grid gap-3 md:grid-cols-2">
            <div>
              <label className="text-xs font-semibold text-slate-500">{'\u041f\u043e\u0440\u0443\u0447\u0438\u0442\u0435\u043b\u044c'}</label>
              <select
                className="mt-2 w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm"
                value={filterAssignedById}
                onChange={(e) => setFilterAssignedById(e.target.value)}
              >
                <option value="">{'\u0412\u0441\u0435'}</option>
                {users.map((user) => (
                  <option key={user.id} value={user.id}>
                    {user.full_name}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="text-xs font-semibold text-slate-500">{'\u0418\u0441\u043f\u043e\u043b\u043d\u0438\u0442\u0435\u043b\u044c'}</label>
              <select
                className="mt-2 w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm"
                value={filterAssigneeId}
                onChange={(e) => setFilterAssigneeId(e.target.value)}
              >
                <option value="">{'\u0412\u0441\u0435'}</option>
                {users.map((user) => (
                  <option key={user.id} value={user.id}>
                    {user.full_name}
                  </option>
                ))}
              </select>
            </div>
          </div>
          {mineQuery.isLoading ? (
            <div className="space-y-2">
              <Skeleton className="h-12" />
              <Skeleton className="h-12" />
            </div>
          ) : mineEmpty ? (
            <div className="rounded-2xl border border-dashed border-slate-300 p-6 text-center text-slate-500">
              {ui.emptyMine}
            </div>
          ) : (
            <div className="rounded-2xl border border-slate-200 bg-white p-3">
              <div className="max-h-[520px] overflow-auto">
                <table className="w-full text-sm">
                  <thead className="text-xs text-slate-500">
                    <tr>
                      <th className="py-2 text-left">{'\u041e\u043f\u0438\u0441\u0430\u043d\u0438\u0435'}</th>
                      <th className="py-2 text-left">{'\u041f\u043e\u0440\u0443\u0447\u0438\u0442\u0435\u043b\u044c'}</th>
                      <th className="py-2 text-left">{'\u0418\u0441\u043f\u043e\u043b\u043d\u0438\u0442\u0435\u043b\u044c'}</th>
                      <th className="py-2 text-left">{'\u041f\u0440\u0438\u043e\u0440\u0438\u0442\u0435\u0442'}</th>
                      <th className="py-2 text-left">{'\u0414\u0435\u0434\u043b\u0430\u0439\u043d'}</th>
                      <th className="py-2 text-left">{'\u0421\u0442\u0430\u0442\u0443\u0441'}</th>
                      <th className="py-2 text-left">{'\u0421\u043e\u0437\u0434\u0430\u043d\u043e'}</th>
                      <th className="py-2 text-left">{'\u0424\u0430\u0439\u043b'}</th>
                      <th className="py-2 text-left">{'\u0414\u0435\u0439\u0441\u0442\u0432\u0438\u044f'}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {mineFiltered.map((assignment) => {
                      const isDone = assignment.status === 'Done' || Boolean(assignment.completed_at)
                      const state = updates[assignment.assignment_id] || {
                        note: '',
                        hours: '',
                        minutes: '',
                        file: null,
                      }
                      return (
                        <React.Fragment key={assignment.assignment_id}>
                          <tr className="border-t">
                            <td className="py-2 font-medium">{assignment.description || '\u041f\u043e\u0440\u0443\u0447\u0435\u043d\u0438\u0435'}</td>
                            <td className="py-2">{assignment.assigned_by_name || '�'}</td>
                            <td className="py-2">{assignment.assignee_name || '�'}</td>
                            <td className="py-2">{assignment.priority || '�'}</td>
                            <td className="py-2">{formatDate(assignment.due_date)}</td>
                            <td className="py-2">
                              <Badge tone={isDone ? 'success' : 'warning'}>
                                {isDone ? '\u0412\u044b\u043f\u043e\u043b\u043d\u0435\u043d\u043e' : '\u0412 \u0440\u0430\u0431\u043e\u0442\u0435'}
                              </Badge>
                            </td>
                            <td className="py-2">{formatDateTime(assignment.created_at)}</td>
                            <td className="py-2">
                              {assignment.attachment_url ? (
                                <div className="flex flex-wrap items-center gap-2">
                                  <span className="text-xs text-slate-500">{assignment.attachment_name || 'file'}</span>
                                  <ActionButton
                                    label={ui.open}
                                    icon={<IconOpen />}
                                    onClick={() => handleOpen(assignment.attachment_url)}
                                  />
                                  <ActionButton
                                    label={ui.download}
                                    icon={<IconDownload />}
                                    onClick={() => handleDownload(assignment.attachment_url, assignment.attachment_name || 'file')}
                                  />
                                </div>
                              ) : (
                                <span className="text-slate-400">{ui.noFile}</span>
                              )}
                            </td>
                            <td className="py-2">
                              {isDone ? (
                                <ActionButton
                                  label={ui.download}
                                  icon={<IconDownload />}
                                  onClick={() =>
                                    handleDownload(assignment.result_file_url, assignment.result_file_name || 'file')
                                  }
                                />
                              ) : (
                                <Button
                                  tone="accent"
                                  onClick={() => {
                                    setCompletingId(assignment.assignment_id)
                                    completeMutation.mutate({ assignmentId: assignment.assignment_id, state })
                                  }}
                                  disabled={completeMutation.isPending && completingId === assignment.assignment_id}
                                >
                                  {completeMutation.isPending && completingId === assignment.assignment_id
                                    ? ui.completing
                                    : ui.complete}
                                </Button>
                              )}
                            </td>
                          </tr>
                          {isDone ? (
                            <tr className="border-t bg-emerald-50/60">
                              <td className="py-2 text-xs text-slate-600" colSpan={9}>
                                <div>{ui.fields.completedAt}: {formatDateTime(assignment.completed_at)}</div>
                                <div>{ui.fields.completedBy}: {assignment.completed_by_name || '�'}</div>
                                <div>{ui.fields.worked}: {formatWorked(assignment.result_worked_minutes)}</div>
                                <div>{ui.fields.note}: {assignment.result_note || '�'}</div>
                                <div>
                                  {ui.fields.resultFile}:{' '}
                                  {assignment.result_file_url ? (
                                    <span className="ml-1 text-xs text-slate-500">
                                      {assignment.result_file_name || 'file'}
                                    </span>
                                  ) : (
                                    <span className="text-slate-400">{ui.noFile}</span>
                                  )}
                                </div>
                              </td>
                            </tr>
                          ) : (
                            <tr className="border-t bg-slate-50/60">
                              <td className="py-2" colSpan={9}>
                                <div className="grid gap-3 md:grid-cols-2">
                                  <div className="md:col-span-2">
                                    <label className="text-xs font-semibold text-slate-500">{ui.fields.note}</label>
                                    <textarea
                                      className="mt-2 w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm shadow-inset focus:border-slate-400 focus:outline-none"
                                      rows={3}
                                      value={state.note}
                                      onChange={(e) => updateState(assignment.assignment_id, { note: e.target.value })}
                                    />
                                  </div>
                                  <div>
                                    <label className="text-xs font-semibold text-slate-500">{'\u041e\u0442\u0440\u0430\u0431\u043e\u0442\u0430\u043d\u043e (\u0447\u0430\u0441\u044b)'}</label>
                                    <Input
                                      type="number"
                                      min="0"
                                      value={state.hours}
                                      onChange={(e) => updateState(assignment.assignment_id, { hours: e.target.value })}
                                      className="mt-2"
                                    />
                                  </div>
                                  <div>
                                    <label className="text-xs font-semibold text-slate-500">{'\u041e\u0442\u0440\u0430\u0431\u043e\u0442\u0430\u043d\u043e (\u043c\u0438\u043d\u0443\u0442\u044b)'}</label>
                                    <Input
                                      type="number"
                                      min="0"
                                      value={state.minutes}
                                      onChange={(e) => updateState(assignment.assignment_id, { minutes: e.target.value })}
                                      className="mt-2"
                                    />
                                  </div>
                                  <div className="md:col-span-2">
                                    <label className="text-xs font-semibold text-slate-500">{ui.fields.resultFile}</label>
                                    <input
                                      type="file"
                                      className="mt-2 block w-full text-sm text-slate-500"
                                      onChange={(e) =>
                                        updateState(assignment.assignment_id, { file: e.target.files?.[0] || null })
                                      }
                                    />
                                  </div>
                                </div>
                              </td>
                            </tr>
                          )}
                        </React.Fragment>
                      )
                    })}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </div>
      )}
    </section>
  )
}

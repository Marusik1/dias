import React, { useEffect, useMemo, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { apiFetch, API_URL } from '../lib/api'
import { useProject } from '../lib/useProject'
import { Button } from '../components/Button'
import { Input } from '../components/Input'
import { Skeleton } from '../components/Skeleton'
import { useToast } from '../lib/useToast'

type TaskItemState = {
  purchased: boolean
  not_purchased: boolean
  purchased_qty: string
  note: string
}

const toBool = (value: any) => value === true || value === 'true' || value === 1 || value === '1'

const formatQty = (value: any) => {
  if (value === null || value === undefined || value === '') return ''
  const num = Number(String(value).replace(',', '.'))
  if (Number.isFinite(num) && Number.isInteger(num)) return String(num)
  return String(value)
}

const formatSystemLabel = (unz?: string, name?: string) => {
  const safeName = String(name || '').trim()
  if (safeName) return safeName
  const text = String(unz || '').trim()
  if (!text) return ''
  if (text.includes('вЂ”')) {
    const parts = text.split('вЂ”').map((p) => p.trim()).filter(Boolean)
    if (parts.length > 1) return parts[parts.length - 1]
  }
  if (text.includes(' - ')) {
    const parts = text.split(' - ').map((p) => p.trim()).filter(Boolean)
    if (parts.length > 1) return parts[parts.length - 1]
  }
  return text
}

const formatDateTime = (value?: string) => {
  if (!value) return 'вЂ”'
  const raw = String(value).trim()
  if (!raw) return 'вЂ”'
  const hasTz = /[zZ]|[+-]\d{2}:?\d{2}$/.test(raw)
  const dt = new Date(hasTz ? raw : `${raw}Z`)
  if (Number.isNaN(dt.getTime())) return raw
  return dt.toLocaleString('ru-RU')
}

export const TasksPage: React.FC = () => {
  const { projectId } = useProject()
  const { push } = useToast()
  const queryClient = useQueryClient()
  const [activeTaskId, setActiveTaskId] = useState<string | null>(null)
  const [statusFilter, setStatusFilter] = useState<'Unassigned' | 'InProgress' | 'Done'>('Unassigned')
  const [systemFilter, setSystemFilter] = useState<string>('')
  const [requestTypeFilter, setRequestTypeFilter] = useState<string>('')
  const [itemEdits, setItemEdits] = useState<Record<string, TaskItemState>>({})
  const [deletingTaskId, setDeletingTaskId] = useState<string | null>(null)
  const [reportMode, setReportMode] = useState(false)
  const [reportProjectId, setReportProjectId] = useState<string>('')
  const [reportRequestType, setReportRequestType] = useState<'spec' | 'manual'>('spec')
  const [reportSpecId, setReportSpecId] = useState<string>('')
  const [reportSystemUnz, setReportSystemUnz] = useState<string>('')
  const [reportItems, setReportItems] = useState<any[]>([])
  const [reportEdits, setReportEdits] = useState<Record<string, any>>({})
  const [reportId, setReportId] = useState<string>('')

  const ui = {
    title: '\u041e\u0442\u0434\u0435\u043b \u0441\u043d\u0430\u0431\u0436\u0435\u043d\u0438\u044f',
    subtitle: '\u0421\u043f\u0438\u0441\u043e\u043a \u0437\u0430\u044f\u0432\u043e\u043a \u0434\u043b\u044f \u0440\u0430\u0431\u043e\u0442\u044b',
    emptyProject:
      '\u0412\u044b\u0431\u0435\u0440\u0438\u0442\u0435 \u043f\u0440\u043e\u0435\u043a\u0442, \u0447\u0442\u043e\u0431\u044b \u0443\u0432\u0438\u0434\u0435\u0442\u044c \u0437\u0430\u0434\u0430\u0447\u0438.',
    emptyTasks: '\u0417\u0430\u0434\u0430\u0447 \u043d\u0435\u0442',
    status: {
      unassigned: '\u041d\u0435 \u043d\u0430\u0437\u043d\u0430\u0447\u0435\u043d\u0430',
      inProgress: '\u0412 \u0440\u0430\u0431\u043e\u0442\u0435',
      done: '\u0412\u044b\u043f\u043e\u043b\u043d\u0435\u043d\u0430',
    },
    open: '\u041e\u0442\u043a\u0440\u044b\u0442\u044c',
    back: '\u041d\u0430\u0437\u0430\u0434',
    save: '\u0421\u043e\u0445\u0440\u0430\u043d\u0438\u0442\u044c',
    saving: '\u0421\u043e\u0445\u0440\u0430\u043d\u0435\u043d\u0438\u0435...',
    saved: '\u0421\u043e\u0445\u0440\u0430\u043d\u0435\u043d\u043e',
    complete: '\u0412\u044b\u043f\u043e\u043b\u043d\u0438\u0442\u044c \u0437\u0430\u0434\u0430\u0447\u0443',
    completing: '\u0412\u044b\u043f\u043e\u043b\u043d\u0435\u043d\u0438\u0435...',
    completed: '\u0417\u0430\u0434\u0430\u0447\u0430 \u0432\u044b\u043f\u043e\u043b\u043d\u0435\u043d\u0430',
    notReady: '\u041d\u0435 \u0432\u0441\u0435 \u043f\u043e\u0437\u0438\u0446\u0438\u0438 \u0437\u0430\u043a\u0440\u044b\u0442\u044b',
    delete: '\u0423\u0434\u0430\u043b\u0438\u0442\u044c',
    deleting: '\u0423\u0434\u0430\u043b\u0435\u043d\u0438\u0435...',
    deleted: '\u0417\u0430\u0434\u0430\u0447\u0430 \u0443\u0434\u0430\u043b\u0435\u043d\u0430',
    confirmDelete: '\u0423\u0434\u0430\u043b\u0438\u0442\u044c \u044d\u0442\u0443 \u0437\u0430\u0434\u0430\u0447\u0443?',
    error: '\u041e\u0448\u0438\u0431\u043a\u0430',
    noteRequired: '\u0414\u043b\u044f \u043e\u0442\u043c\u0435\u0442\u043a\u0438 \"\u041d\u0435 \u0437\u0430\u043a\u0443\u043f\u043b\u0435\u043d\u043e\" \u043d\u0443\u0436\u043d\u043e \u0443\u043a\u0430\u0437\u0430\u0442\u044c \u043f\u0440\u0438\u043c\u0435\u0447\u0430\u043d\u0438\u0435.',
    assignRequired: '\u041d\u0430\u0437\u043d\u0430\u0447\u044c\u0442\u0435 \u0438\u0441\u043f\u043e\u043b\u043d\u0438\u0442\u0435\u043b\u044f',
    noAccess: '\u041d\u0435\u0442 \u043f\u0440\u0430\u0432 \u0434\u043b\u044f \u0438\u0437\u043c\u0435\u043d\u0435\u043d\u0438\u044f',
    assignExecutor: '\u041d\u0430\u0437\u043d\u0430\u0447\u0438\u0442\u044c \u0438\u0441\u043f\u043e\u043b\u043d\u0438\u0442\u0435\u043b\u044f',
    selectExecutor: '\u0412\u044b\u0431\u0435\u0440\u0438\u0442\u0435 \u0438\u0441\u043f\u043e\u043b\u043d\u0438\u0442\u0435\u043b\u044f',
    assigning: '\u041d\u0430\u0437\u043d\u0430\u0447\u0435\u043d\u0438\u0435...',
    assigned: '\u0418\u0441\u043f\u043e\u043b\u043d\u0438\u0442\u0435\u043b\u044c \u043d\u0430\u0437\u043d\u0430\u0447\u0435\u043d',
    fields: {
      project: '\u041f\u0440\u043e\u0435\u043a\u0442',
      spec: '\u0421\u043f\u0435\u0446\u0438\u0444\u0438\u043a\u0430\u0446\u0438\u044f',
      system: '\u0421\u0438\u0441\u0442\u0435\u043c\u0430',
      assignedBy: '\u041a\u0442\u043e \u043f\u043e\u0440\u0443\u0447\u0438\u043b',
      assignedByPhone: '\u0422\u0435\u043b\u0435\u0444\u043e\u043d \u043f\u043e\u0440\u0443\u0447\u0438\u0432\u0448\u0435\u0433\u043e',
      executor: '\u041a\u0442\u043e \u0438\u0441\u043f\u043e\u043b\u043d\u044f\u0435\u0442',
      executorPhone: '\u0422\u0435\u043b\u0435\u0444\u043e\u043d \u0438\u0441\u043f\u043e\u043b\u043d\u0438\u0442\u0435\u043b\u044f',
      assignedAt: '\u0414\u0430\u0442\u0430 \u043d\u0430\u0437\u043d\u0430\u0447\u0435\u043d\u0438\u044f',
      priority: '\u041f\u0440\u0438\u043e\u0440\u0438\u0442\u0435\u0442',
      status: '\u0421\u0442\u0430\u0442\u0443\u0441',
      completedBy: '\u0412\u044b\u043f\u043e\u043b\u043d\u0438\u043b',
      completedAt: '\u0414\u0430\u0442\u0430 \u0432\u044b\u043f\u043e\u043b\u043d\u0435\u043d\u0438\u044f',
    },
    table: {
      name: '\u041d\u0430\u0438\u043c\u0435\u043d\u043e\u0432\u0430\u043d\u0438\u0435',
      unit: '\u0415\u0434.',
      qty: '\u041a\u043e\u043b-\u0432\u043e',
      specQty: '\u041a\u043e\u043b-\u0432\u043e \u043f\u043e \u0441\u043f\u0435\u0446\u0438\u0444\u0438\u043a\u0430\u0446\u0438\u0438',
      noteRequest: '\u041f\u0440\u0438\u043c\u0435\u0447\u0430\u043d\u0438\u0435',
      purchasedQty: '\u0417\u0430\u043a\u0443\u043f\u043b\u0435\u043d\u043e (\u043a\u043e\u043b-\u0432\u043e)',
      purchased: '\u0417\u0430\u043a\u0443\u043f\u043b\u0435\u043d\u043e',
      notPurchased: '\u041d\u0435 \u0437\u0430\u043a\u0443\u043f\u043b\u0435\u043d\u043e',
      noteTask: '\u041f\u0440\u0438\u043c\u0435\u0447\u0430\u043d\u0438\u0435',
    },
  }

  const formatStatus = (value?: string) => {
    if (value === 'Unassigned') return ui.status.unassigned
    if (value === 'InProgress') return ui.status.inProgress
    if (value === 'Done') return ui.status.done
    return value || ''
  }

  const { data: meData } = useQuery({
    queryKey: ['me'],
    queryFn: () => apiFetch('/auth/me'),
  })
  const currentUser = meData?.user || null
  const currentRole = String(currentUser?.role || '').trim().toLowerCase()
  const currentUsername = String(currentUser?.username || '').trim().toLowerCase()
  const isTaskExecutor = currentRole === 'task_executor'
  const isAdmin = currentUsername === 'admin' || currentRole === 'СЂСѓРєРѕРІРѕРґРёС‚РµР»СЊ' || currentRole === 'lead'

  const { data: systemsData } = useQuery({
    queryKey: ['systems'],
    queryFn: () => apiFetch('/reference/systems'),
  })
  const systems = (systemsData || []) as any[]

  const { data: projectsData } = useQuery({
    queryKey: ['projects'],
    queryFn: () => apiFetch('/projects'),
  })
  const projects = (projectsData || []) as any[]

  useEffect(() => {
    if (!reportProjectId && projectId) setReportProjectId(projectId)
  }, [projectId, reportProjectId])

  const { data: reportSpecsData } = useQuery({
    queryKey: ['report-specs', reportProjectId],
    queryFn: () => apiFetch(`/projects/${reportProjectId}/specs`),
    enabled: Boolean(reportProjectId) && reportRequestType === 'spec',
  })
  const reportSpecs = (reportSpecsData || []) as any[]

  const { data: reportData, isLoading: reportLoading } = useQuery({
    queryKey: ['supply-report', reportProjectId, reportRequestType, reportSpecId, reportSystemUnz],
    queryFn: () =>
      apiFetch(
        `/supply-report?project_id=${reportProjectId}&request_type=${reportRequestType}&spec_id=${reportSpecId || ''}&system_unz=${encodeURIComponent(
          reportSystemUnz || ''
        )}`
      ),
    enabled:
      reportMode &&
      Boolean(reportProjectId) &&
      (reportRequestType !== 'spec' || Boolean(reportSpecId)),
  })

  const { data: executorsData } = useQuery({
    queryKey: ['task-executors'],
    queryFn: () => apiFetch('/reference/users?role=task_executor'),
    enabled: isAdmin,
  })
  const executorOptions = (executorsData || []) as any[]
  const [selectedExecutorName, setSelectedExecutorName] = useState('')

  const { data: tasksData, isLoading: tasksLoading } = useQuery({
    queryKey: ['tasks', projectId, statusFilter, systemFilter, requestTypeFilter],
    queryFn: () =>
      apiFetch(
        `/tasks?project_id=${projectId || ''}&type=purchase_request&status=${statusFilter}&system_unz=${encodeURIComponent(
          systemFilter || ''
        )}&request_type=${requestTypeFilter || ''}`
      ),
    enabled: Boolean(projectId),
    refetchOnMount: 'always',
    refetchOnWindowFocus: true,
  })

  const tasks = (tasksData || []) as any[]

  const { data: taskDetail, isLoading: taskLoading } = useQuery({
    queryKey: ['task', activeTaskId],
    queryFn: () => apiFetch(`/tasks/${activeTaskId}`),
    enabled: Boolean(activeTaskId),
  })

  const taskItems = (taskDetail?.items || []) as any[]
  const taskExecutor =
    String(taskDetail?.task?.executor_name || taskDetail?.task?.assignee || '').trim()
  const currentUserName = String(currentUser?.full_name || '').trim()
  const isTaskDone = taskDetail?.task?.status === 'Done' || Boolean(taskDetail?.task?.done_at)
  const canAssign =
    Boolean(activeTaskId) &&
    (isTaskExecutor || isAdmin) &&
    !isTaskDone &&
    (isAdmin || !taskExecutor || taskExecutor === currentUserName)
  const isExecutor = Boolean(taskExecutor) && String(currentUser?.full_name || '').trim() === taskExecutor
  const canEdit = (isExecutor || isAdmin) && !isTaskDone

  useEffect(() => {
    if (!activeTaskId) {
      setSelectedExecutorName('')
      return
    }
    setSelectedExecutorName(taskExecutor || '')
  }, [activeTaskId, taskExecutor])

  useEffect(() => {
    if (!taskItems.length) return
    const initial: Record<string, TaskItemState> = {}
    taskItems.forEach((item) => {
      const reqQty = Number(item.qty_request || 0)
      const purchasedQty = Number(item.purchased_qty || 0)
      const notPurchased = toBool(item.not_purchased)
      const purchased = !notPurchased && reqQty > 0 ? purchasedQty >= reqQty : false
      initial[item.request_item_id] = {
        purchased,
        not_purchased: notPurchased,
        purchased_qty: purchasedQty ? String(purchasedQty) : '',
        note: (item.note_task || '').toString(),
      }
    })
    setItemEdits(initial)
  }, [taskItems])

  useEffect(() => {
    if (!reportMode) return
    if (!reportData?.items) {
      setReportItems([])
      setReportId('')
      return
    }
    setReportItems(reportData.items)
    setReportId(reportData.report_id || '')
    setReportEdits({})
  }, [reportData, reportMode])

  useEffect(() => {
    if (!reportMode) return
    setReportItems([])
    setReportId('')
    setReportEdits({})
    if (reportRequestType === 'spec') {
      setReportSystemUnz('')
    } else {
      setReportSpecId('')
    }
  }, [reportRequestType, reportMode])

  const updateReportField = (key: string, field: string, value: any) => {
    setReportEdits((prev) => ({
      ...prev,
      [key]: {
        ...(prev[key] || {}),
        [field]: value,
      },
    }))
  }

  const saveReport = useMutation({
    mutationFn: async () => {
      if (!reportProjectId) throw new Error('Р’С‹Р±РµСЂРёС‚Рµ РїСЂРѕРµРєС‚')
      if (reportRequestType === 'spec' && !reportSpecId) throw new Error('Р’С‹Р±РµСЂРёС‚Рµ СЃРїРµС†РёС„РёРєР°С†РёСЋ')
      const payload = {
        project_id: reportProjectId,
        request_type: reportRequestType,
        spec_id: reportRequestType === 'spec' ? reportSpecId : '',
        system_unz: reportRequestType === 'manual' ? reportSystemUnz : '',
        system_name:
          reportRequestType === 'manual'
            ? (systems.find((s) => String(s.unz) === String(reportSystemUnz))?.name || '')
            : '',
        items: reportItems
          .filter((row) => !row.is_section)
          .map((row) => {
            const key = String(row.key || '')
            const edits = reportEdits[key] || {}
            return {
              item_key: key,
              source_item_id: row.item_id || row.source_item_id || '',
              pos: edits.pos ?? row.pos ?? '',
              name: edits.name ?? row.name ?? '',
              type_mark: edits.type_mark ?? row.type_mark ?? '',
              code: edits.code ?? row.code ?? '',
              manufacturer: edits.manufacturer ?? row.manufacturer ?? '',
              unit: edits.unit ?? row.unit ?? '',
              qty: row.qty ?? '',
              actual_shipped: edits.actual_shipped ?? row.actual_shipped ?? '',
              note: edits.note ?? row.note ?? '',
              doc_note: edits.doc_note ?? row.doc_note ?? '',
            }
          }),
      }
      return apiFetch('/supply-report/save', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      })
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['supply-report'] })
      push('РћС‚С‡РµС‚ СЃРѕС…СЂР°РЅРµРЅ', 'success')
    },
    onError: (err: any) => push(err.message || 'РћС€РёР±РєР° СЃРѕС…СЂР°РЅРµРЅРёСЏ', 'error'),
  })

  const uploadReportDocs = async (row: any, files: FileList | null) => {
    if (!files || files.length === 0) return
    if (!reportId || !row.report_item_id) {
      push('РЎРЅР°С‡Р°Р»Р° СЃРѕС…СЂР°РЅРёС‚Рµ РѕС‚С‡РµС‚', 'error')
      return
    }
    const form = new FormData()
    Array.from(files).forEach((file) => form.append('files', file))
    try {
      await apiFetch(`/supply-report/${reportId}/items/${row.report_item_id}/documents`, {
        method: 'POST',
        body: form,
      })
      queryClient.invalidateQueries({ queryKey: ['supply-report'] })
      push('Р”РѕРєСѓРјРµРЅС‚С‹ Р·Р°РіСЂСѓР¶РµРЅС‹', 'success')
    } catch (err: any) {
      push(err.message || 'РћС€РёР±РєР° Р·Р°РіСЂСѓР·РєРё', 'error')
    }
  }

  const deleteReportDoc = async (docId: string) => {
    try {
      await apiFetch(`/supply-report/documents/${docId}`, { method: 'DELETE' })
      queryClient.invalidateQueries({ queryKey: ['supply-report'] })
      push('\u0414\u043e\u043a\u0443\u043c\u0435\u043d\u0442 \u0443\u0434\u0430\u043b\u0435\u043d', 'success')
    } catch (err: any) {
      push(err.message || '\u041e\u0448\u0438\u0431\u043a\u0430 \u0443\u0434\u0430\u043b\u0435\u043d\u0438\u044f', 'error')
    }
  }

  const downloadReportDoc = async (doc: any) => {
    try {
      const res = await apiFetch(`/supply-report/documents/${doc.doc_id}`)
      const blob = await (res as Response).blob()
      const url = window.URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = doc.name || 'document'
      document.body.appendChild(a)
      a.click()
      a.remove()
      window.URL.revokeObjectURL(url)
    } catch (err: any) {
      push(err.message || '\u041e\u0448\u0438\u0431\u043a\u0430 \u0441\u043a\u0430\u0447\u0438\u0432\u0430\u043d\u0438\u044f', 'error')
    }
  }

  const updateItem = (id: string, patch: Partial<TaskItemState>, reqQty?: number) => {
    setItemEdits((prev) => {
      const current = prev[id] || { purchased: false, not_purchased: false, purchased_qty: '', note: '' }
      const next = { ...current, ...patch }
      if (patch.purchased) {
        next.not_purchased = false
        if (typeof reqQty === 'number' && reqQty >= 0) next.purchased_qty = String(reqQty)
      }
      if (patch.not_purchased) {
        next.purchased = false
        next.purchased_qty = ''
      }
      if (patch.purchased_qty !== undefined) {
        next.purchased = false
        next.not_purchased = false
      }
      return { ...prev, [id]: next }
    })
  }

  const payloadItems = useMemo(() => {
    return taskItems.map((item) => {
      const state = itemEdits[item.request_item_id] || {
        purchased: false,
        not_purchased: false,
        purchased_qty: '',
        note: '',
      }
      const purchasedQtyRaw = state.purchased_qty || ''
      const purchasedQty = Number(String(purchasedQtyRaw).replace(',', '.'))
      return {
        request_item_id: item.request_item_id,
        purchased: Boolean(state.purchased),
        not_purchased: Boolean(state.not_purchased),
        purchased_qty: Number.isFinite(purchasedQty) ? purchasedQty : null,
        note: state.note || '',
      }
    })
  }, [taskItems, itemEdits])

  const canComplete = useMemo(() => {
    if (!taskItems.length) return false
    return taskItems.every((item) => {
      const state = itemEdits[item.request_item_id] || {
        purchased: false,
        not_purchased: false,
        purchased_qty: '',
        note: '',
      }
      const reqQty = Number(item.qty_request || 0)
      if (state.not_purchased) return true
      if (reqQty <= 0) return true
      if (state.purchased) return true
      const purchasedQty = Number(String(state.purchased_qty || '').replace(',', '.')) || 0
      return purchasedQty > 0
    })
  }, [taskItems, itemEdits])

  const updateTask = useMutation({
    mutationFn: () =>
      apiFetch(`/tasks/${activeTaskId}/update`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ items: payloadItems }),
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['tasks'] })
      queryClient.invalidateQueries({ queryKey: ['task', activeTaskId] })
      queryClient.invalidateQueries({ queryKey: ['request-base'] })
      queryClient.invalidateQueries({ queryKey: ['request-base-spec'] })
      queryClient.invalidateQueries({ queryKey: ['requests'] })
      push(ui.saved, 'success')
    },
    onError: (err: any) => push(err.message || ui.error, 'error'),
  })

  const assignTask = useMutation({
    mutationFn: (executorName: string) =>
      apiFetch(`/tasks/${activeTaskId}/assign`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ executor_name: executorName }),
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['tasks'] })
      queryClient.invalidateQueries({ queryKey: ['task', activeTaskId] })
      setStatusFilter('InProgress')
      push(ui.assigned, 'success')
    },
    onError: (err: any) => push(err.message || ui.error, 'error'),
  })

  const completeTask = useMutation({
    mutationFn: async (taskId: string) => {
      await apiFetch(`/tasks/${taskId}/update`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ items: payloadItems }),
      })
      return apiFetch(`/tasks/${taskId}/complete`, { method: 'POST' })
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['tasks'] })
      queryClient.invalidateQueries({ queryKey: ['task', activeTaskId] })
      queryClient.invalidateQueries({ queryKey: ['request-base'] })
      queryClient.invalidateQueries({ queryKey: ['request-base-spec'] })
      queryClient.invalidateQueries({ queryKey: ['requests'] })
      setActiveTaskId(null)
      push(ui.completed, 'success')
    },
    onError: (err: any) => push(err.message || ui.error, 'error'),
  })

  const deleteTask = useMutation({
    mutationFn: (taskId: string) =>
      apiFetch(`/tasks/${taskId}`, {
        method: 'DELETE',
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['tasks'] })
      setActiveTaskId(null)
      setDeletingTaskId(null)
      push(ui.deleted, 'success')
    },
    onError: (err: any) => {
      setDeletingTaskId(null)
      push(err.message || ui.error, 'error')
    },
  })

  const handleSave = () => {
    if (!taskExecutor && !isAdmin) {
      push(ui.assignRequired, 'error')
      return
    }
    if (!canEdit) {
      push(ui.noAccess, 'error')
      return
    }
    for (const item of payloadItems) {
      if (item.purchased && item.not_purchased) {
        push(ui.error, 'error')
        return
      }
      if (item.not_purchased && !String(item.note || '').trim()) {
        push(ui.noteRequired, 'error')
        return
      }
    }
    updateTask.mutate()
  }

  const handleComplete = () => {
    if (!taskExecutor) {
      push(ui.assignRequired, 'error')
      return
    }
    if (!canEdit) {
      push(ui.noAccess, 'error')
      return
    }
    if (!canComplete) {
      push(ui.notReady, 'error')
      return
    }
    for (const item of payloadItems) {
      if (item.purchased && item.not_purchased) {
        push(ui.error, 'error')
        return
      }
      if (item.not_purchased && !String(item.note || '').trim()) {
        push(ui.noteRequired, 'error')
        return
      }
    }
    if (activeTaskId) completeTask.mutate(activeTaskId)
  }

  return (
    <section className="glass grid-card p-6">
      <div className="mb-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 className="text-lg font-semibold">{ui.title}</h2>
            <p className="text-sm text-slate-500">{ui.subtitle}</p>
          </div>
          <Button tone={reportMode ? 'accent' : 'ghost'} onClick={() => setReportMode((v) => !v)}>
            РћС‚С‡РµС‚ РїРѕСЃС‚Р°РІРєРё
          </Button>
        </div>
        {!reportMode ? (
          <>
            <div className="mt-3 flex flex-wrap gap-2">
              <Button
                tone={statusFilter === 'Unassigned' ? 'accent' : 'ghost'}
                onClick={() => setStatusFilter('Unassigned')}
              >
                {ui.status.unassigned}
              </Button>
              <Button
                tone={statusFilter === 'InProgress' ? 'accent' : 'ghost'}
                onClick={() => setStatusFilter('InProgress')}
              >
                {ui.status.inProgress}
              </Button>
              <Button
                tone={statusFilter === 'Done' ? 'accent' : 'ghost'}
                onClick={() => setStatusFilter('Done')}
              >
                {ui.status.done}
              </Button>
            </div>
            <div className="mt-3 flex flex-wrap items-center gap-2">
              <select
                className="min-w-[240px] rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm"
                value={systemFilter}
                onChange={(e) => setSystemFilter(e.target.value)}
              >
                <option value="">Р’СЃРµ СЃРёСЃС‚РµРјС‹</option>
                {systems.map((system) => (
                  <option key={system.unz || system.system_id || system.name} value={system.unz || system.name || ''}>
                    {system.name || system.unz}
                  </option>
                ))}
              </select>
              <select
                className="min-w-[240px] rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm"
                value={requestTypeFilter}
                onChange={(e) => setRequestTypeFilter(e.target.value)}
              >
                <option value="">Р’СЃРµ Р·Р°СЏРІРєРё</option>
                <option value="spec">РќР° РѕСЃРЅРѕРІРµ СЃРїРµС†РёС„РёРєР°С†РёРё</option>
                <option value="manual">РќР° РѕСЃРЅРѕРІРµ РїСЂРѕС‡РёС… РґР°РЅРЅС‹С…</option>
              </select>
            </div>
          </>
        ) : null}
      </div>
      {reportMode ? (
        <div className="space-y-4">
          <div className="grid gap-3 md:grid-cols-4">
            <select
              className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm"
              value={reportProjectId}
              onChange={(e) => {
                setReportProjectId(e.target.value)
                setReportSpecId('')
              }}
            >
              <option value="">РџСЂРѕРµРєС‚</option>
              {projects.map((project) => (
                <option key={project.project_id} value={project.project_id}>
                  {project.project_name}
                </option>
              ))}
            </select>
            <select
              className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm"
              value={reportRequestType}
              onChange={(e) => {
                const value = e.target.value === 'manual' ? 'manual' : 'spec'
                setReportRequestType(value)
                setReportSpecId('')
              }}
            >
              <option value="spec">РќР° РѕСЃРЅРѕРІРµ СЃРїРµС†РёС„РёРєР°С†РёРё</option>
              <option value="manual">РќР° РѕСЃРЅРѕРІРµ РїСЂРѕС‡РёС… РґР°РЅРЅС‹С…</option>
            </select>
            <select
              className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm"
              value={reportSpecId}
              onChange={(e) => setReportSpecId(e.target.value)}
              disabled={reportRequestType !== 'spec'}
            >
              <option value="">РЎРїРµС†РёС„РёРєР°С†РёСЏ</option>
              {reportSpecs.map((spec) => (
                <option key={spec.spec_id} value={spec.spec_id}>
                  {spec.spec_name}
                </option>
              ))}
            </select>
            <select
              className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm"
              value={reportSystemUnz}
              onChange={(e) => setReportSystemUnz(e.target.value)}
            >
              <option value="">РЎРёСЃС‚РµРјР°</option>
              {systems.map((system) => (
                <option key={system.unz || system.system_id || system.name} value={system.unz || system.name || ''}>
                  {formatSystemLabel(system.unz, system.name)}
                </option>
              ))}
            </select>
          </div>

          <div className="flex items-center justify-end">
            <Button tone="accent" onClick={() => saveReport.mutate()} disabled={saveReport.isPending}>
              {saveReport.isPending ? 'РЎРѕС…СЂР°РЅРµРЅРёРµ...' : 'РЎРѕС…СЂР°РЅРёС‚СЊ'}
            </Button>
          </div>

          {reportLoading ? (
            <div className="space-y-2">
              <Skeleton className="h-12" />
              <Skeleton className="h-12" />
            </div>
          ) : reportItems.length === 0 ? (
            <div className="rounded-2xl border border-dashed border-slate-300 p-8 text-center text-slate-500">
              РќРµС‚ РґР°РЅРЅС‹С…
            </div>
          ) : (
            <div className="max-w-full overflow-x-auto rounded-3xl border border-slate-200 bg-white">
              <table className="w-full text-sm">
                <thead className="text-xs text-slate-500">
                  <tr>
                    <th className="py-2 text-left">{'\u2116'}</th>
                    <th className="py-2 text-left">{'\u041d\u0430\u0438\u043c\u0435\u043d\u043e\u0432\u0430\u043d\u0438\u0435 \u043c\u0430\u0442\u0435\u0440\u0438\u0430\u043b\u0430 \u043f\u043e \u0441\u043f\u0435\u0446\u0438\u0444\u0438\u043a\u0430\u0446\u0438\u0438'}</th>
                    <th className="py-2 text-left">{'\u0422\u0438\u043f, \u043c\u0430\u0440\u043a\u0430, \u043e\u0431\u043e\u0437\u043d\u0430\u0447\u0435\u043d\u0438\u0435 \u0434\u043e\u043a\u0443\u043c\u0435\u043d\u0442\u0430, \u043e\u043f\u0440\u043e\u0441\u043d\u043e\u0433\u043e \u043b\u0438\u0441\u0442\u0430'}</th>
                    <th className="py-2 text-left">{'\u041a\u043e\u0434 \u043e\u0431\u043e\u0440\u0443\u0434\u043e\u0432\u0430\u043d\u0438\u044f, \u0438\u0437\u0434\u0435\u043b\u0438\u044f, \u043c\u0430\u0442\u0435\u0440\u0438\u0430\u043b\u0430'}</th>
                    <th className="py-2 text-left">{'\u0417\u0430\u0432\u043e\u0434-\u0438\u0437\u0433\u043e\u0442\u043e\u0432\u0438\u0442\u0435\u043b\u044c'}</th>
                    <th className="py-2 text-left">{'\u0415\u0434. \u0438\u0437\u043c'}</th>
                    <th className="py-2 text-left">{'\u041a\u043e\u043b\u0438\u0447\u0435\u0441\u0442\u0432\u043e'}</th>
                    <th className="py-2 text-left">{'\u0424\u0430\u043a\u0442\u0438\u0447\u0435\u0441\u043a\u0438 \u043e\u0442\u0433\u0440\u0443\u0436\u0435\u043d\u043d\u043e\u0435'}</th>
                    <th className="py-2 text-left">{'\u041f\u0440\u0438\u043c\u0435\u0447\u0430\u043d\u0438\u0435'}</th>
                    <th className="py-2 text-left">{'\u0417\u0430\u043a\u0443\u043f\u043b\u0435\u043d\u043e (\u043a\u043e\u043b-\u0432\u043e)'}</th>
                    <th className="py-2 text-left">{'\u0414\u043e\u043a\u0443\u043c\u0435\u043d\u0442'}</th>
                    <th className="py-2 text-left">{'\u041f\u0440\u0438\u043c\u0435\u0447\u0430\u043d\u0438\u0435 \u043a \u0434\u043e\u043a\u0443\u043c\u0435\u043d\u0442\u0443'}</th>
                  </tr>
                </thead>
                <tbody>
                  {reportItems.map((row) => {
                    const isSection =
                      Boolean(row.is_section) ||
                      (!row.pos &&
                        !row.type_mark &&
                        !row.code &&
                        !row.manufacturer &&
                        !row.unit &&
                        Number(row.qty || 0) === 0)
                    const edits = reportEdits[String(row.key || '')] || {}
                    return (
                      <tr key={row.key} className={`border-t ${isSection ? 'bg-amber-100 font-semibold' : ''}`}>
                        <td className="py-2">{isSection ? '' : row.pos || 'вЂ”'}</td>
                        <td className="py-2">{row.name || 'вЂ”'}</td>
                        <td className="py-2">{isSection ? '' : row.type_mark || 'вЂ”'}</td>
                        <td className="py-2">{isSection ? '' : row.code || 'вЂ”'}</td>
                        <td className="py-2">{isSection ? '' : row.manufacturer || 'вЂ”'}</td>
                        <td className="py-2">{isSection ? '' : row.unit || 'вЂ”'}</td>
                        <td className="py-2">{isSection ? null : formatQty(row.qty ?? '')}</td>
                        <td className="py-2">
                          {isSection ? null : (
                            <Input
                              value={edits.actual_shipped ?? row.actual_shipped ?? ''}
                              onChange={(e) =>
                                updateReportField(String(row.key || ''), 'actual_shipped', e.target.value)
                              }
                            />
                          )}
                        </td>
                        <td className="py-2">
                          {isSection ? null : (
                            <Input
                              value={edits.note ?? row.note ?? ''}
                              onChange={(e) => updateReportField(String(row.key || ''), 'note', e.target.value)}
                            />
                          )}
                        </td>
                        <td className="py-2">
                          {isSection ? null : (() => {
                            const purchased = Number(row.purchased_qty || 0)
                            const specQty = Number(row.qty || 0)
                            const badgeClass =
                              specQty > 0 && purchased >= specQty
                                ? purchased > specQty
                                  ? 'bg-rose-100 text-rose-700'
                                  : 'bg-emerald-100 text-emerald-700'
                                : 'bg-slate-100 text-slate-600'
                            return (
                              <span className={`inline-flex min-w-[2rem] justify-center rounded-full px-2 py-0.5 text-xs font-semibold ${badgeClass}`}>
                                {formatQty(purchased)}
                              </span>
                            )
                          })()}
                        </td>
                        <td className="py-2">
                          {isSection ? null : (
                            <div className="space-y-1">
                              <input
                                type="file"
                                multiple
                                onChange={(e) => uploadReportDocs(row, e.target.files)}
                              />
                              {Array.isArray(row.documents) && row.documents.length > 0 ? (
                                <div className="flex flex-col gap-1 text-xs">
                                  {row.documents.map((doc) => (
                                    <div key={doc.doc_id} className="flex items-center gap-2">
                                      <button
                                        type="button"
                                        className="text-slate-600 hover:text-slate-900"
                                        onClick={() => downloadReportDoc(doc)}
                                      >
                                        {doc.name}
                                      </button>
                                      <button
                                        type="button"
                                        className="text-rose-600 hover:text-rose-700"
                                        onClick={() => deleteReportDoc(doc.doc_id)}
                                      >
                                        {'\u0423\u0434\u0430\u043b\u0438\u0442\u044c'}
                                      </button>
                                    </div>
                                  ))}
                                </div>
                              ) : null}
                            </div>
                          )}
                        </td>
                        <td className="py-2">
                          {isSection ? null : (
                            <Input
                              value={edits.doc_note ?? row.doc_note ?? ''}
                              onChange={(e) => updateReportField(String(row.key || ''), 'doc_note', e.target.value)}
                            />
                          )}
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>
      ) : !projectId ? (
        <div className="rounded-2xl border border-dashed border-slate-300 p-8 text-center text-slate-500">
          {ui.emptyProject}
        </div>
      ) : tasksLoading ? (
        <div className="space-y-2">
          <Skeleton className="h-12" />
          <Skeleton className="h-12" />
        </div>
      ) : tasks.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-slate-300 p-8 text-center text-slate-500">
          {ui.emptyTasks}
        </div>
      ) : (
        <div className="space-y-4">
          {!activeTaskId ? (
            <div className="grid gap-4 md:grid-cols-2">
              {tasks.map((task) => (
                <div key={task.task_id} className="rounded-2xl border border-slate-200 bg-white p-4 shadow-soft">
                  <div className="text-sm font-semibold">{task.title}</div>
                  <div className="mt-2 space-y-1 text-xs text-slate-500">
                    <div>{ui.fields.project}: {task.project_name || ''}</div>
                    {task.request_type === 'manual' ? (
                      <div>РћСЃРЅРѕРІР°РЅРёРµ: РќР° РѕСЃРЅРѕРІРµ РїСЂРѕС‡РёС… РґР°РЅРЅС‹С…</div>
                    ) : (
                      <div>{ui.fields.spec}: {task.spec_name || ''}</div>
                    )}
                    <div>{ui.fields.system}: {formatSystemLabel(task.system_unz, task.system_name)}</div>
                    <div>{ui.fields.status}: {formatStatus(task.status)}</div>
                    {task.started_at ? (
                      <div>{ui.fields.assignedAt}: {formatDateTime(task.started_at)}</div>
                    ) : null}
                    <div>{ui.fields.assignedBy}: {task.assigned_by_name || ''}</div>
                    {task.assigned_by_phone ? (
                      <div>{ui.fields.assignedByPhone}: {task.assigned_by_phone}</div>
                    ) : null}
                    <div>{ui.fields.executor}: {task.executor_name || ''}</div>
                    {task.executor_phone ? (
                      <div>{ui.fields.executorPhone}: {task.executor_phone}</div>
                    ) : null}
                    <div>{ui.fields.priority}: {task.priority || ''}</div>
                    {task.status === 'Done' ? (
                      <div className="pt-1 text-emerald-600">
                        {ui.fields.completedBy}: {task.completed_by_name || 'вЂ”'} В· {ui.fields.completedAt}:{' '}
                        {formatDateTime(task.done_at)}
                      </div>
                    ) : null}
                  </div>
                  <div className="mt-3 flex flex-wrap gap-2">
                    <Button tone="accent" onClick={() => setActiveTaskId(task.task_id)}>
                      {ui.open}
                    </Button>
                    <Button
                      tone="ghost"
                      className="text-rose-600 hover:text-rose-700"
                      onClick={() => {
                        if (!window.confirm(ui.confirmDelete)) return
                        setDeletingTaskId(task.task_id)
                        deleteTask.mutate(task.task_id)
                      }}
                      disabled={deleteTask.isPending && deletingTaskId === task.task_id}
                    >
                      {deleteTask.isPending && deletingTaskId === task.task_id ? ui.deleting : ui.delete}
                    </Button>
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <div className="space-y-4">
              <div className="flex items-center justify-between">
                <Button tone="ghost" onClick={() => setActiveTaskId(null)}>
                  {ui.back}
                </Button>
                {isTaskExecutor || isAdmin ? (
                  <div className="flex flex-wrap gap-2">
                    <Button
                      onClick={handleSave}
                      disabled={updateTask.isPending || !canEdit || (!taskExecutor && !isAdmin)}
                      tone="ghost"
                    >
                      {updateTask.isPending ? ui.saving : ui.save}
                    </Button>
                    {taskDetail?.task?.status !== 'Done' ? (
                      <Button
                        onClick={handleComplete}
                        disabled={!taskExecutor || !canComplete || completeTask.isPending || !canEdit}
                        tone="accent"
                      >
                        {completeTask.isPending ? ui.completing : ui.complete}
                      </Button>
                    ) : null}
                  </div>
                ) : null}
              </div>

              {taskLoading ? (
                <div className="space-y-2">
                  <Skeleton className="h-10" />
                  <Skeleton className="h-10" />
                </div>
              ) : (
                <div className="rounded-2xl border border-slate-200 bg-white p-3">
                  <div className="mb-2 text-sm font-semibold">{taskDetail?.task?.title || ''}</div>
                  {taskDetail?.task ? (
                    <div className="mb-3 rounded-xl border border-slate-200 bg-slate-50/60 p-3 text-xs text-slate-600">
                      <div className="grid gap-2 md:grid-cols-2">
                        <div>{ui.fields.status}: {formatStatus(taskDetail.task.status)}</div>
                        {taskDetail.task.started_at ? (
                          <div>{ui.fields.assignedAt}: {formatDateTime(taskDetail.task.started_at)}</div>
                        ) : null}
                        <div>{ui.fields.assignedBy}: {taskDetail?.request?.assigned_by_name || ''}</div>
                        <div>{ui.fields.assignedByPhone}: {taskDetail?.request?.assigned_by_phone || ''}</div>
                        <div>{ui.fields.executor}: {taskExecutor || ''}</div>
                        <div>{ui.fields.executorPhone}: {taskDetail?.request?.executor_phone || taskDetail?.task?.executor_phone || ''}</div>
                      </div>
                      {isTaskExecutor && !isTaskDone ? (
                        <div className="mt-3 flex flex-wrap gap-2">
                          <Button
                            tone="ghost"
                            onClick={() => currentUserName && assignTask.mutate(currentUserName)}
                            disabled={!canAssign || !currentUserName || assignTask.isPending}
                          >
                            {assignTask.isPending ? ui.assigning : '\u0412\u0437\u044f\u0442\u044c \u0437\u0430\u0434\u0430\u0447\u0443'}
                          </Button>
                        </div>
                      ) : null}
                      {isAdmin && !isTaskDone ? (
                        <div className="mt-3 flex flex-wrap items-center gap-2">
                          <select
                            className="min-w-[240px] rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm"
                            value={selectedExecutorName}
                            onChange={(e) => setSelectedExecutorName(e.target.value)}
                          >
                            <option value="">{ui.selectExecutor}</option>
                            {executorOptions.map((executor) => (
                              <option key={executor.user_id || executor.id || executor.full_name} value={executor.full_name}>
                                {executor.full_name}
                              </option>
                            ))}
                          </select>
                          <Button
                            tone="ghost"
                            onClick={() => selectedExecutorName && assignTask.mutate(selectedExecutorName)}
                            disabled={!canAssign || !selectedExecutorName || assignTask.isPending}
                          >
                            {assignTask.isPending ? ui.assigning : ui.assignExecutor}
                          </Button>
                        </div>
                      ) : null}
                    </div>
                  ) : null}
                  <div className="max-h-[520px] overflow-auto">
                    <table className="w-full text-sm">
                      <thead className="text-xs text-slate-500">
                        <tr>
                          <th className="py-2 text-left">{'\u2116'}</th>
                          <th className="py-2 text-left">
                            {'\u041d\u0430\u0438\u043c\u0435\u043d\u043e\u0432\u0430\u043d\u0438\u0435 \u043c\u0430\u0442\u0435\u0440\u0438\u0430\u043b\u0430 \u043f\u043e \u0441\u043f\u0435\u0446\u0438\u0444\u0438\u043a\u0430\u0446\u0438\u0438'}
                          </th>
                          <th className="py-2 text-left">
                            {'\u0422\u0438\u043f, \u043c\u0430\u0440\u043a\u0430, \u043e\u0431\u043e\u0437\u043d\u0430\u0447\u0435\u043d\u0438\u0435 \u0434\u043e\u043a\u0443\u043c\u0435\u043d\u0442\u0430, \u043e\u043f\u0440\u043e\u0441\u043d\u043e\u0433\u043e \u043b\u0438\u0441\u0442\u0430'}
                          </th>
                          <th className="py-2 text-left">
                            {'\u041a\u043e\u0434 \u043e\u0431\u043e\u0440\u0443\u0434\u043e\u0432\u0430\u043d\u0438\u044f, \u0438\u0437\u0434\u0435\u043b\u0438\u044f, \u043c\u0430\u0442\u0435\u0440\u0438\u0430\u043b\u0430'}
                          </th>
                          <th className="py-2 text-left">{'\u0417\u0430\u0432\u043e\u0434-\u0438\u0437\u0433\u043e\u0442\u043e\u0432\u0438\u0442\u0435\u043b\u044c'}</th>
                          <th className="py-2 text-left">{'\u0415\u0434. \u0438\u0437\u043c'}</th>
                          <th className="py-2 text-left">{'\u041a\u043e\u043b\u0438\u0447\u0435\u0441\u0442\u0432\u043e'}</th>
                          <th className="py-2 text-left">{'\u041f\u0440\u0438\u043c\u0435\u0447\u0430\u043d\u0438\u0435'}</th>
                          <th className="py-2 text-left">{'\u0417\u0430\u043a\u0443\u043f\u043b\u0435\u043d\u043e (\u043a\u043e\u043b-\u0432\u043e)'}</th>
                          <th className="py-2 text-left">{'\u0417\u0430\u043a\u0443\u043f\u043b\u0435\u043d\u043e'}</th>
                          <th className="py-2 text-left">{'\u041d\u0435 \u0437\u0430\u043a\u0443\u043f\u043b\u0435\u043d\u043e'}</th>
                          <th className="py-2 text-left">{'\u041f\u0440\u0438\u043c\u0435\u0447\u0430\u043d\u0438\u0435 \u043a \u0437\u0430\u0434\u0430\u0447\u0435'}</th>
                        </tr>
                      </thead>
                      <tbody>
                        {taskItems.map((item) => {
                          const state = itemEdits[item.request_item_id] || {
                            purchased: false,
                            not_purchased: false,
                            purchased_qty: '',
                            note: '',
                          }
                          const reqQty = Number(item.qty_request || 0)
                          const editableRow = canEdit && reqQty > 0
                          return (
                            <tr key={item.request_item_id} className="border-t">
                              <td className="py-2">{item.pos || ""}</td>
                              <td className="py-2">{item.name || ""}</td>
                              <td className="py-2">{item.type_mark || "\u2014"}</td>
                              <td className="py-2">{item.code || item.article || "\u2014"}</td>
                              <td className="py-2">{item.manufacturer || item.vendor || "\u2014"}</td>
                              <td className="py-2">{item.unit || "\u2014"}</td>
                              <td className="py-2">{formatQty(item.qty_request)}</td>
                              <td className="py-2">{item.note_request || ""}</td>
                              <td className="py-2">
                                {reqQty > 0 ? (
                                  <Input
                                    value={state.purchased_qty}
                                    onChange={(e) =>
                                      updateItem(item.request_item_id, { purchased_qty: e.target.value }, reqQty)
                                    }
                                    disabled={!editableRow}
                                  />
                                ) : (
                                  <span className="text-slate-400">вЂ”</span>
                                )}
                              </td>
                              <td className="py-2">
                                {reqQty > 0 ? (
                                  <input
                                    type="checkbox"
                                    checked={state.purchased}
                                    onChange={(e) =>
                                      updateItem(item.request_item_id, { purchased: e.target.checked }, reqQty)
                                    }
                                    disabled={!editableRow}
                                  />
                                ) : (
                                  <span className="text-slate-400">вЂ”</span>
                                )}
                              </td>
                              <td className="py-2">
                                {reqQty > 0 ? (
                                  <input
                                    type="checkbox"
                                    checked={state.not_purchased}
                                    onChange={(e) =>
                                      updateItem(item.request_item_id, { not_purchased: e.target.checked }, reqQty)
                                    }
                                    disabled={!editableRow}
                                  />
                                ) : (
                                  <span className="text-slate-400">вЂ”</span>
                                )}
                              </td>
                              <td className="py-2">
                                {reqQty > 0 ? (
                                  <Input
                                    value={state.note}
                                    className={state.not_purchased && !state.note.trim() ? 'border-rose-300' : ''}
                                    onChange={(e) => updateItem(item.request_item_id, { note: e.target.value }, reqQty)}
                                    disabled={!editableRow}
                                  />
                                ) : (
                                  <span className="text-slate-400">вЂ”</span>
                                )}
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
          )}
        </div>
      )}
    </section>
  )
}

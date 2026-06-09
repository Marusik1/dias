import React, { useEffect, useMemo, useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { apiFetch } from '../lib/api'
import { Button } from './Button'
import { useToast } from '../lib/useToast'

type NotificationRow = {
  notification_id: string
  title: string
  message: string
  created_at?: string
  is_read?: boolean
  type?: string
  entity_type?: string
  entity_id?: string
}

const BellIcon: React.FC = () => (
  <svg viewBox="0 0 24 24" aria-hidden="true" className="h-[22px] w-[22px]">
    <path
      d="M12 3.2c3.9 0 7 3.1 7 7v3.4l1.6 2H3.4l1.6-2V10.2c0-3.9 3.1-7 7-7Z"
      fill="currentColor"
      opacity="0.95"
    />
    <path
      d="M9.5 18.1a2.5 2.5 0 0 0 5 0"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.6"
      strokeLinecap="round"
    />
    <path
      d="M9.1 7.4c.9-1.1 2.1-1.7 3.5-1.7"
      fill="none"
      stroke="white"
      strokeWidth="1.5"
      strokeLinecap="round"
      opacity="0.8"
    />
  </svg>
)

const formatTime = (value?: string) => {
  if (!value) return '—'
  const dt = new Date(value)
  if (Number.isNaN(dt.getTime())) return value
  return dt.toLocaleString('ru-RU')
}

export const NotificationsBell: React.FC = () => {
  const queryClient = useQueryClient()
  const { push } = useToast()
  const [open, setOpen] = useState(false)
  const containerRef = useRef<HTMLDivElement | null>(null)

  const { data } = useQuery({
    queryKey: ['notifications'],
    queryFn: () => apiFetch('/notifications'),
    refetchInterval: 60000,
    refetchOnWindowFocus: true,
  })

  const items = (data as any)?.items || []
  const unreadCount = (data as any)?.unread_count || 0

  const markRead = useMutation({
    mutationFn: (id: string) => apiFetch(`/notifications/${id}/read`, { method: 'POST' }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['notifications'] }),
    onError: (err: any) => push(err.message || 'Ошибка', 'error'),
  })

  const markAll = useMutation({
    mutationFn: () => apiFetch('/notifications/read-all', { method: 'POST' }),
    onSuccess: () => {
      queryClient.setQueryData(['notifications'], (old: any) => {
        if (!old?.items) return old
        return {
          ...old,
          unread_count: 0,
          items: old.items.map((item: any) => ({ ...item, is_read: true })),
        }
      })
      queryClient.invalidateQueries({ queryKey: ['notifications'] })
    },
    onError: (err: any) => push(err.message || 'Ошибка', 'error'),
  })

  const clearAll = useMutation({
    mutationFn: () => apiFetch('/notifications/clear', { method: 'POST' }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['notifications'] }),
    onError: (err: any) => push(err.message || 'Ошибка', 'error'),
  })

  useEffect(() => {
    if (!open) return
    const handler = (event: MouseEvent) => {
      if (!containerRef.current) return
      if (!containerRef.current.contains(event.target as Node)) {
        setOpen(false)
      }
    }
    document.addEventListener('mousedown', handler)
    return () => document.removeEventListener('mousedown', handler)
  }, [open])

  const ordered = useMemo(() => items as NotificationRow[], [items])

  return (
    <div className="relative" ref={containerRef}>
      <button
        type="button"
        onClick={() => setOpen((prev) => !prev)}
        className="group relative flex h-11 w-11 items-center justify-center rounded-2xl border border-slate-200 bg-white text-slate-700 shadow-soft transition hover:-translate-y-0.5 hover:border-amber-200 hover:text-amber-700"
      >
        <span className="absolute inset-0 rounded-2xl bg-gradient-to-br from-amber-100/70 via-white to-slate-100 opacity-0 transition group-hover:opacity-100" />
        <span className="relative">
          <BellIcon />
        </span>
        {unreadCount > 0 ? (
          <span className="absolute -right-1 -top-1">
            <span className="absolute inline-flex h-5 w-5 animate-ping rounded-full bg-coral/40" />
            <span className="relative flex h-5 min-w-[20px] items-center justify-center rounded-full bg-coral px-1 text-[10px] font-semibold text-white shadow-soft">
              {unreadCount}
            </span>
          </span>
        ) : null}
      </button>

      {open ? (
        <div className="absolute right-0 top-12 z-30 w-[360px] rounded-2xl border border-slate-200 bg-white p-3 shadow-soft">
          <div className="mb-3 flex items-center justify-between">
            <div className="text-sm font-semibold text-slate-700">Уведомления</div>
            <div className="flex items-center gap-2">
              <Button
                tone="ghost"
                className="text-xs"
                onClick={() => markAll.mutate()}
                disabled={markAll.isPending}
              >
                Прочитать все
              </Button>
              <Button
                tone="ghost"
                className="text-xs text-rose-600 hover:text-rose-700"
                onClick={() => clearAll.mutate()}
                disabled={clearAll.isPending || ordered.length === 0}
              >
                Очистить
              </Button>
            </div>
          </div>

          {ordered.length === 0 ? (
            <div className="rounded-xl border border-dashed border-slate-200 p-4 text-center text-xs text-slate-500">
              Уведомлений нет
            </div>
          ) : (
            <div className="max-h-[360px] space-y-2 overflow-auto pr-1 scrollbar-thin">
              {ordered.map((note) => (
                <div
                  key={note.notification_id}
                  className={`rounded-xl border p-3 text-xs ${
                    note.is_read ? 'border-slate-200 bg-white' : 'border-amber-200 bg-amber-50/70'
                  }`}
                >
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <div className="text-sm font-semibold text-slate-800">{note.title}</div>
                      <div className="mt-1 text-slate-600">{note.message}</div>
                      <div className="mt-2 text-[11px] text-slate-400">{formatTime(note.created_at)}</div>
                    </div>
                    {!note.is_read ? (
                      <button
                        type="button"
                        className="rounded-full border border-slate-200 px-2 py-1 text-[10px] font-semibold text-slate-500 transition hover:bg-slate-100"
                        onClick={() => markRead.mutate(note.notification_id)}
                      >
                        Прочитано
                      </button>
                    ) : null}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      ) : null}
    </div>
  )
}

import React, { useEffect, useMemo, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { apiFetch, getAdminPassword } from '../lib/api'
import { Input } from '../components/Input'
import { Button } from '../components/Button'
import { Skeleton } from '../components/Skeleton'
import { useToast } from '../lib/useToast'

const ui = {
  title: 'Аккаунт',
  subtitle: 'Профиль и настройки',
  profileTitle: 'Профиль',
  fullName: 'ФИО',
  username: 'Логин',
  phone: 'Телефон',
  save: 'Сохранить',
  saved: 'Сохранено',
  passwordTitle: 'Смена пароля',
  oldPassword: 'Старый пароль',
  newPassword: 'Новый пароль',
  changePassword: 'Изменить',
  passwordChanged: 'Пароль обновлён',
  adminPassword: 'Пароль администратора',
  adminSaved: 'Пароль сохранён',
  dbTitle: 'База данных',
  usersTitle: 'Пользователи',
  activityTitle: 'Активность',
  noActivity: 'Нет активности',
  noUsers: 'Нет пользователей',
  loading: 'Загрузка...',
}

const formatDateTime = (value?: string) => {
  if (!value) return ''
  const raw = String(value).trim()
  if (!raw) return ''
  const hasTz = /[zZ]|[+-]\d{2}:?\d{2}$/.test(raw)
  const dt = new Date(hasTz ? raw : `${raw}Z`)
  if (Number.isNaN(dt.getTime())) return raw
  return dt.toLocaleString('ru-RU', {
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  })
}

const getSeenState = (value?: string) => {
  const raw = String(value || '').trim()
  if (!raw) return { label: 'был —', isOnline: false }
  const hasTz = /[zZ]|[+-]\d{2}:?\d{2}$/.test(raw)
  const dt = new Date(hasTz ? raw : `${raw}Z`)
  if (Number.isNaN(dt.getTime())) return { label: `был ${raw}`, isOnline: false }
  const diffMs = Date.now() - dt.getTime()
  if (diffMs >= 0 && diffMs < 2 * 60 * 1000) return { label: 'онлайн', isOnline: true }
  const formatted = formatDateTime(raw)
  return { label: `был ${formatted || raw}`, isOnline: false }
}

export const AccountPage: React.FC = () => {
  const { push } = useToast()
  const queryClient = useQueryClient()

  const [fullName, setFullName] = useState('')
  const [phone, setPhone] = useState('')
  const [oldPassword, setOldPassword] = useState('')
  const [newPassword, setNewPassword] = useState('')
  const [adminPassword, setAdminPassword] = useState(getAdminPassword())

  const { data: meData, isLoading: meLoading } = useQuery({
    queryKey: ['me'],
    queryFn: () => apiFetch('/auth/me'),
  })
  const currentUser = meData?.user || null
  const currentUsername = String(currentUser?.username || '').trim().toLowerCase()
  const isAdmin = currentUsername === 'admin'

  useEffect(() => {
    if (!currentUser) return
    setFullName(String(currentUser?.full_name || ''))
    setPhone(String(currentUser?.phone || ''))
  }, [currentUser?.full_name, currentUser?.phone])

  const { data: activityData, isLoading: activityLoading } = useQuery({
    queryKey: ['me-activity'],
    queryFn: () => apiFetch('/me/activity?limit=30'),
  })
  const logs = (activityData?.logs || []) as any[]

  const { data: dbData } = useQuery({
    queryKey: ['db-health'],
    queryFn: () => apiFetch('/health/db'),
  })

  const { data: usersData, isLoading: usersLoading } = useQuery({
    queryKey: ['users-status'],
    queryFn: () => apiFetch('/reference/users'),
    enabled: isAdmin,
    refetchInterval: 60000,
  })

  const users = (usersData || []) as any[]
  const usersSorted = useMemo(() => {
    return [...users].sort((a, b) => String(a?.full_name || '').localeCompare(String(b?.full_name || '')))
  }, [users])

  const updateProfile = useMutation({
    mutationFn: async () => {
      if (!currentUser) throw new Error('Нет данных пользователя')
      const payload: any = {}
      const nextFullName = fullName.trim()
      const nextPhone = phone.trim()
      if (nextFullName && nextFullName !== String(currentUser.full_name || '').trim()) {
        payload.full_name = nextFullName
      }
      if (nextPhone !== String(currentUser.phone || '').trim()) {
        payload.phone = nextPhone
      }
      if (Object.keys(payload).length === 0) return
      return apiFetch('/auth/update-profile', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      })
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['me'] })
      push(ui.saved, 'success')
    },
    onError: (err: any) => push(err.message || 'Ошибка сохранения', 'error'),
  })

  const changePassword = useMutation({
    mutationFn: () =>
      apiFetch('/auth/change-password', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ old_password: oldPassword, new_password: newPassword }),
      }),
    onSuccess: () => {
      setOldPassword('')
      setNewPassword('')
      push(ui.passwordChanged, 'success')
    },
    onError: (err: any) => push(err.message || 'Ошибка смены пароля', 'error'),
  })

  const saveAdminPassword = () => {
    if (!adminPassword) return
    sessionStorage.setItem('admin_password', adminPassword)
    localStorage.removeItem('admin_password')
    push(ui.adminSaved, 'success')
  }

  if (meLoading) {
    return (
      <div className="rounded-2xl border border-dashed border-slate-300 p-8 text-center text-slate-500">
        {ui.loading}
      </div>
    )
  }

  return (
    <div className="grid gap-6 lg:grid-cols-[1.05fr_0.95fr]">
      <div className="space-y-6">
        <section className="glass grid-card p-6">
          <div className="mb-4">
            <h2 className="text-lg font-semibold">{ui.title}</h2>
            <p className="text-sm text-slate-500">{ui.subtitle}</p>
          </div>

          <div className="space-y-3">
            <div className="text-xs uppercase tracking-widest text-slate-500">{ui.profileTitle}</div>
            <Input
              placeholder={ui.fullName}
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
            />
            <Input
              placeholder={ui.username}
              value={String(currentUser?.username || '')}
              readOnly
            />
            <Input
              placeholder={ui.phone}
              value={phone}
              onChange={(e) => setPhone(e.target.value)}
            />
            <Button
              tone="accent"
              onClick={() => updateProfile.mutate()}
              disabled={updateProfile.isPending}
            >
              {updateProfile.isPending ? '...' : ui.save}
            </Button>
          </div>
        </section>

        <section className="glass grid-card p-6">
          <div className="mb-4 text-xs uppercase tracking-widest text-slate-500">{ui.passwordTitle}</div>
          <div className="space-y-3">
            <Input
              type="password"
              placeholder={ui.oldPassword}
              value={oldPassword}
              onChange={(e) => setOldPassword(e.target.value)}
            />
            <Input
              type="password"
              placeholder={ui.newPassword}
              value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)}
            />
            <Button
              tone="ghost"
              onClick={() => changePassword.mutate()}
              disabled={!oldPassword || !newPassword || changePassword.isPending}
            >
              {changePassword.isPending ? '...' : ui.changePassword}
            </Button>
          </div>
        </section>

        {isAdmin ? (
          <section className="glass grid-card p-6">
            <div className="mb-4 text-xs uppercase tracking-widest text-slate-500">{ui.adminPassword}</div>
            <div className="flex flex-wrap gap-2">
              <Input
                type="password"
                value={adminPassword}
                onChange={(e) => setAdminPassword(e.target.value)}
              />
              <Button tone="ghost" onClick={saveAdminPassword}>
                {ui.save}
              </Button>
            </div>
          </section>
        ) : null}

        <section className="glass grid-card p-6">
          <div className="mb-2 text-xs uppercase tracking-widest text-slate-500">{ui.dbTitle}</div>
          <div className="space-y-1 text-sm">
            <div className="font-semibold">
              {String(dbData?.backend || '').toLowerCase() === 'postgres' ? 'Postgres' : 'Excel'}
            </div>
            {dbData?.url ? (
              <div className="text-xs text-slate-500 break-all">{dbData.url}</div>
            ) : null}
          </div>
        </section>
      </div>

      <div className="space-y-6">
        {isAdmin ? (
          <section className="glass grid-card p-6">
            <div className="mb-3 text-xs uppercase tracking-widest text-slate-500">{ui.usersTitle}</div>
            {usersLoading ? (
              <div className="space-y-2">
                <Skeleton className="h-8" />
                <Skeleton className="h-8" />
                <Skeleton className="h-8" />
              </div>
            ) : usersSorted.length === 0 ? (
              <div className="text-sm text-slate-500">{ui.noUsers}</div>
            ) : (
              <div className="space-y-2">
                {usersSorted.map((user) => {
                  const seen = getSeenState(user.last_seen_at)
                  const statusClass = seen.isOnline
                    ? 'bg-emerald-100 text-emerald-700'
                    : 'bg-slate-100 text-slate-600'
                  return (
                    <div key={user.id || user.user_id || user.username || user.full_name} className="flex items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm">
                      <div className="min-w-0">
                        <div className="font-medium truncate">{user.full_name || ''}</div>
                        <div className="text-xs text-slate-500 truncate">{user.username || ''}</div>
                      </div>
                      <span className={`shrink-0 rounded-full px-2 py-1 text-xs font-semibold ${statusClass}`}>
                        {seen.label}
                      </span>
                    </div>
                  )
                })}
              </div>
            )}
          </section>
        ) : null}

        <section className="glass grid-card p-6">
          <div className="mb-3 text-xs uppercase tracking-widest text-slate-500">{ui.activityTitle}</div>
          {activityLoading ? (
            <div className="space-y-2">
              <Skeleton className="h-8" />
              <Skeleton className="h-8" />
            </div>
          ) : logs.length === 0 ? (
            <div className="text-sm text-slate-500">{ui.noActivity}</div>
          ) : (
            <div className="space-y-2">
              {logs.map((log) => (
                <div key={`${log.ts}-${log.action}-${log.actor}`} className="rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs text-slate-600">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="font-semibold text-slate-700">{log.action || '—'}</div>
                    <div>{formatDateTime(log.ts) || log.ts || '—'}</div>
                  </div>
                  {log.actor ? <div className="mt-1">{log.actor}</div> : null}
                </div>
              ))}
            </div>
          )}
        </section>
      </div>
    </div>
  )
}

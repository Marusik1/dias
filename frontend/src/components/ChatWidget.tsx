import React, { useEffect, useMemo, useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { apiFetch } from '../lib/api'
import { useProject } from '../lib/useProject'
import { Button } from './Button'
import { Input } from './Input'
import { useToast } from '../lib/useToast'

type ChatAttachment = {
  file_id: string
  name: string
  url: string
}

type ChatMessage = {
  message_id: string
  project_id: string
  user_id: string
  user_name: string
  user_phone?: string
  text: string
  attachments?: ChatAttachment[]
  created_at?: string
  edited_at?: string
  deleted_at?: string
  is_deleted?: boolean
  is_edited?: boolean
}

const formatTime = (value?: string) => {
  if (!value) return '—'
  const dt = new Date(value)
  if (Number.isNaN(dt.getTime())) return value
  return dt.toLocaleString('ru-RU')
}

const getLastSeenKey = (projectId: string) => `chat_last_seen_${projectId}`

export const ChatWidget: React.FC = () => {
  const { projectId } = useProject()
  const { push } = useToast()
  const queryClient = useQueryClient()
  const [open, setOpen] = useState(false)
  const [text, setText] = useState('')
  const [files, setFiles] = useState<File[]>([])
  const [fileKey, setFileKey] = useState(0)
  const [editId, setEditId] = useState<string | null>(null)
  const [editText, setEditText] = useState('')
  const scrollRef = useRef<HTMLDivElement | null>(null)
  const [autoScroll, setAutoScroll] = useState(true)
  const [lastSeen, setLastSeen] = useState<string>('')
  const [emojiOpen, setEmojiOpen] = useState(false)

  const emojiList = [
    '😀',
    '😁',
    '😂',
    '😊',
    '😉',
    '😍',
    '😘',
    '😎',
    '🤔',
    '😅',
    '😭',
    '😡',
    '👍',
    '👎',
    '🙏',
    '👏',
    '🔥',
    '✅',
    '❗',
    '🎯',
    '🚀',
    '📌',
    '📎',
  ]

  const { data: meData } = useQuery({
    queryKey: ['me'],
    queryFn: () => apiFetch('/auth/me'),
  })
  const currentUser = (meData as any)?.user || null
  const currentUserId = String(currentUser?.id || currentUser?.user_id || '')
  const currentRole = String(currentUser?.role || '').trim().toLowerCase()
  const currentUsername = String(currentUser?.username || '').trim().toLowerCase()
  const isAdmin = currentUsername === 'admin' || currentRole === 'руководитель' || currentRole === 'lead'

  const { data } = useQuery({
    queryKey: ['chat', projectId],
    queryFn: () => apiFetch(`/chat/messages?project_id=${projectId || ''}&limit=200&offset=0`),
    enabled: Boolean(projectId),
    refetchInterval: 8000,
    refetchOnWindowFocus: true,
  })

  const messages = ((data as any)?.items || []) as ChatMessage[]

  useEffect(() => {
    if (!projectId) {
      setLastSeen('')
      return
    }
    setLastSeen(localStorage.getItem(getLastSeenKey(projectId)) || '')
  }, [projectId])

  const newCount = useMemo(() => {
    if (!projectId || !messages.length) return 0
    if (!lastSeen) return messages.length
    return messages.filter((m) => (m.created_at || '') > lastSeen).length
  }, [messages, projectId, lastSeen])

  useEffect(() => {
    if (!open || !projectId || !messages.length) return
    const latest = messages[messages.length - 1]?.created_at || ''
    if (latest) {
      localStorage.setItem(getLastSeenKey(projectId), latest)
      setLastSeen(latest)
    }
  }, [open, projectId, messages])

  useEffect(() => {
    const container = scrollRef.current
    if (!container) return
    const handleScroll = () => {
      const nearBottom = container.scrollHeight - container.scrollTop - container.clientHeight < 80
      setAutoScroll(nearBottom)
    }
    container.addEventListener('scroll', handleScroll)
    return () => container.removeEventListener('scroll', handleScroll)
  }, [])

  useEffect(() => {
    if (!autoScroll) return
    const container = scrollRef.current
    if (!container) return
    container.scrollTop = container.scrollHeight
  }, [messages, autoScroll])

  const sendMessage = useMutation({
    mutationFn: async (payload: { text: string; files: File[] }) => {
      if (!projectId) throw new Error('Выберите проект')
      if (!payload.text.trim() && payload.files.length === 0) {
        throw new Error('Введите сообщение или добавьте файл')
      }
      const form = new FormData()
      form.append('project_id', projectId)
      form.append('text', payload.text.trim())
      payload.files.forEach((file) => form.append('files', file))
      return apiFetch('/chat/messages', { method: 'POST', body: form })
    },
    onMutate: async (payload) => {
      if (!projectId) return {}
      await queryClient.cancelQueries({ queryKey: ['chat', projectId] })
      const previous = queryClient.getQueryData(['chat', projectId])
      const optimisticId = `tmp_${Date.now()}`
      const optimisticAttachments = payload.files.map((file, index) => ({
        file_id: `tmp_${optimisticId}_${index}`,
        name: file.name,
        url: '',
      }))
      const optimisticMessage: ChatMessage = {
        message_id: optimisticId,
        project_id: projectId,
        user_id: currentUserId,
        user_name: currentUser?.full_name || 'Вы',
        user_phone: currentUser?.phone || '',
        text: payload.text.trim(),
        attachments: optimisticAttachments,
        created_at: new Date().toISOString(),
        edited_at: '',
        deleted_at: '',
      }
      queryClient.setQueryData(['chat', projectId], (old: any) => {
        const items = old?.items || []
        return { ...(old || {}), items: [...items, optimisticMessage] }
      })
      setText('')
      setFiles([])
      setFileKey((v) => v + 1)
      return { previous, optimisticId }
    },
    onError: (err: any, _payload, ctx: any) => {
      if (ctx?.previous) {
        queryClient.setQueryData(['chat', projectId], ctx.previous)
      }
      push(err.message || 'Ошибка', 'error')
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['chat', projectId] })
    },
  })

  const updateMessage = useMutation({
    mutationFn: async (payload: { messageId: string; text: string }) =>
      apiFetch(`/chat/messages/${payload.messageId}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ text: payload.text }),
      }),
    onMutate: async (payload) => {
      if (!projectId) return {}
      await queryClient.cancelQueries({ queryKey: ['chat', projectId] })
      const previous = queryClient.getQueryData(['chat', projectId])
      const nowIso = new Date().toISOString()
      queryClient.setQueryData(['chat', projectId], (old: any) => {
        const items = (old?.items || []).map((item: ChatMessage) => {
          if (item.message_id !== payload.messageId) return item
          return {
            ...item,
            text: payload.text,
            edited_at: nowIso,
            is_edited: true,
          }
        })
        return { ...(old || {}), items }
      })
      setEditId(null)
      setEditText('')
      return { previous }
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['chat', projectId] })
    },
    onError: (err: any, _payload, ctx: any) => {
      if (ctx?.previous) {
        queryClient.setQueryData(['chat', projectId], ctx.previous)
      }
      push(err.message || 'Ошибка', 'error')
    },
  })

  const deleteMessage = useMutation({
    mutationFn: async (messageId: string) =>
      apiFetch(`/chat/messages/${messageId}`, { method: 'DELETE' }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['chat', projectId] })
    },
    onError: (err: any) => push(err.message || 'Ошибка', 'error'),
  })

  const handleOpenFile = async (url?: string) => {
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

  if (!projectId) {
    return (
      <button
        type="button"
        className="fixed bottom-6 right-6 z-40 rounded-full bg-ink px-4 py-3 text-xs font-semibold text-white shadow-soft"
      >
        Выберите проект
      </button>
    )
  }

  const getInitials = (name?: string) => {
    const safe = String(name || '').trim()
    if (!safe) return 'U'
    const parts = safe.split(' ').filter(Boolean)
    const initials = parts.slice(0, 2).map((part) => part[0].toUpperCase())
    return initials.join('') || 'U'
  }

  return (
    <>
      <button
        type="button"
        onClick={() => setOpen((prev) => !prev)}
        className="fixed bottom-6 right-6 z-40 flex h-11 w-11 items-center justify-center rounded-full border border-slate-200 bg-white text-slate-700 shadow-sm transition hover:-translate-y-0.5"
      >
        <span className="text-base font-semibold">Чат</span>
        {newCount > 0 ? (
          <span className="absolute -right-1 -top-1 flex h-5 min-w-[20px] items-center justify-center rounded-full border border-white bg-ink px-1 text-[10px] font-semibold text-white">
            {newCount}
          </span>
        ) : null}
      </button>

      <div
        className={`fixed bottom-20 right-6 z-40 w-[360px] rounded-xl border border-slate-200 bg-white shadow-sm transition ${
          open ? 'opacity-100' : 'pointer-events-none opacity-0'
        }`}
      >
        <div className="flex items-center justify-between border-b border-slate-200 px-4 py-3">
          <div className="text-sm font-semibold text-slate-700">Чат проекта</div>
          <button className="text-xs text-slate-500" onClick={() => setOpen(false)}>
            Свернуть
          </button>
        </div>
        <div className="flex h-[420px] flex-col">
          <div
            ref={scrollRef}
            className="flex-1 space-y-3 overflow-auto bg-white px-4 py-3 scrollbar-thin"
          >
            {messages.length === 0 ? (
              <div className="rounded-xl border border-dashed border-slate-200 p-4 text-center text-xs text-slate-500">
                Сообщений пока нет
              </div>
            ) : (
              messages.map((msg) => {
                const isOwner = String(msg.user_id || '') === currentUserId
                const canManage = isOwner || isAdmin
                const isDeleted = Boolean(msg.deleted_at || msg.is_deleted)
                const isEditing = editId === msg.message_id
                const initials = getInitials(msg.user_name)
                return (
                  <div
                    key={msg.message_id}
                    className={`flex gap-3 ${
                      isOwner ? 'flex-row-reverse text-right' : 'flex-row text-left'
                    }`}
                  >
                    <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full border border-slate-200 bg-white text-[10px] font-semibold text-slate-500">
                      {initials}
                    </div>
                    <div
                      className={`max-w-[240px] rounded-xl border px-3 py-2 ${
                        isOwner ? 'border-slate-200 bg-slate-50' : 'border-slate-200 bg-white'
                      }`}
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div>
                          <div className="text-[11px] font-semibold text-slate-700">
                            {msg.user_name || 'Пользователь'} {msg.user_phone ? `· ${msg.user_phone}` : ''}
                          </div>
                          <div className="text-[10px] text-slate-400">{formatTime(msg.created_at)}</div>
                        </div>
                        {canManage && !isDeleted ? (
                          <div className="flex gap-2">
                            <button
                              type="button"
                              className="text-[10px] text-slate-500 hover:text-slate-700"
                              onClick={() => {
                                setEditId(msg.message_id)
                                setEditText(msg.text || '')
                              }}
                            >
                              Редактировать
                            </button>
                            <button
                              type="button"
                              className="text-[10px] text-rose-600 hover:text-rose-700"
                              onClick={() => deleteMessage.mutate(msg.message_id)}
                            >
                              Удалить
                            </button>
                          </div>
                        ) : null}
                      </div>

                      <div className="mt-2">
                        {isDeleted ? (
                          <span className="text-slate-400">Сообщение удалено</span>
                        ) : isEditing ? (
                          <div className="space-y-2">
                            <textarea
                              className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs shadow-inset focus:border-slate-400 focus:outline-none"
                              rows={3}
                              value={editText}
                              onChange={(e) => setEditText(e.target.value)}
                            />
                            <div className="flex gap-2">
                              <Button
                                tone="ghost"
                                onClick={() =>
                                  updateMessage.mutate({ messageId: msg.message_id, text: editText.trim() })
                                }
                                disabled={updateMessage.isPending}
                              >
                                {updateMessage.isPending ? 'Сохранение...' : 'Сохранить'}
                              </Button>
                              <Button tone="ghost" onClick={() => setEditId(null)}>
                                Отмена
                              </Button>
                            </div>
                          </div>
                        ) : (
                          <div className="text-sm text-slate-700">
                            {msg.text || <span className="text-slate-400">Без текста</span>}
                            {msg.is_edited ? (
                              <span className="ml-2 text-[11px] text-slate-400">(изменено)</span>
                            ) : null}
                          </div>
                        )}
                      </div>

                    {msg.attachments && msg.attachments.length > 0 ? (
                      <div className="mt-2 space-y-1">
                        {msg.attachments.map((att) => (
                          <div key={att.file_id} className="flex flex-wrap items-center gap-2 text-[10px]">
                            <span className="text-slate-500">{att.name}</span>
                            {att.url ? (
                              <>
                                <button
                                  type="button"
                                  className="rounded-full border border-slate-200 px-2 py-0.5 text-[10px] text-slate-600 hover:bg-slate-100"
                                  onClick={() => handleOpenFile(att.url)}
                                >
                                  Открыть
                                </button>
                                <button
                                  type="button"
                                  className="rounded-full border border-slate-200 px-2 py-0.5 text-[10px] text-slate-600 hover:bg-slate-100"
                                  onClick={() => handleDownload(att.url, att.name)}
                                >
                                  Скачать
                                </button>
                              </>
                            ) : (
                              <span className="text-slate-400">загрузка...</span>
                            )}
                          </div>
                        ))}
                      </div>
                    ) : null}
                    </div>
                  </div>
                )
              })
            )}
          </div>

          <div className="border-t border-slate-200 p-3">
            <div className="space-y-2">
              <textarea
                className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs shadow-inset focus:border-slate-400 focus:outline-none"
                rows={3}
                placeholder="Напишите сообщение"
                value={text}
                onChange={(e) => setText(e.target.value)}
              />
              <div className="flex flex-wrap items-center justify-between gap-2">
                <button
                  type="button"
                  className="rounded-full border border-slate-200 px-3 py-1 text-[10px] font-semibold text-slate-600 transition hover:bg-slate-100"
                  onClick={() => setEmojiOpen((prev) => !prev)}
                >
                  😊 Эмоджи
                </button>
                {emojiOpen ? (
                  <div className="flex flex-wrap gap-1">
                    {emojiList.map((emoji) => (
                      <button
                        key={emoji}
                        type="button"
                        className="rounded-lg border border-slate-200 px-2 py-1 text-xs transition hover:bg-slate-100"
                        onClick={() => setText((prev) => `${prev}${emoji}`)}
                      >
                        {emoji}
                      </button>
                    ))}
                  </div>
                ) : null}
              </div>
              <div className="flex items-center justify-between gap-2">
                <input
                  key={fileKey}
                  type="file"
                  multiple
                  className="block text-xs text-slate-500"
                  onChange={(e) => setFiles(Array.from(e.target.files || []))}
                />
                <Button
                  tone="accent"
                  onClick={() => sendMessage.mutate({ text, files })}
                  disabled={sendMessage.isPending}
                >
                  {sendMessage.isPending ? 'Отправка...' : 'Отправить'}
                </Button>
              </div>
              {files.length > 0 ? (
                <div className="text-[11px] text-slate-500">
                  Файлы: {files.map((f) => f.name).join(', ')}
                </div>
              ) : null}
            </div>
          </div>
        </div>
      </div>
    </>
  )
}

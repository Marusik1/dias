import React from 'react'

export const Badge: React.FC<{ children: React.ReactNode; tone?: 'warning' | 'info' | 'success' }> = ({
  children,
  tone = 'info'
}) => {
  const toneClass =
    tone === 'warning'
      ? 'bg-amber-100 text-amber-800'
      : tone === 'success'
      ? 'bg-emerald-100 text-emerald-800'
      : 'bg-slate-100 text-slate-700'
  return <span className={`rounded-full px-3 py-1 text-xs font-semibold ${toneClass}`}>{children}</span>
}

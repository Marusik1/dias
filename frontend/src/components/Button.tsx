import React from 'react'

export const Button: React.FC<
  React.ButtonHTMLAttributes<HTMLButtonElement> & { tone?: 'dark' | 'light' | 'ghost' | 'accent' }
> = ({ className = '', tone = 'dark', ...props }) => {
  const toneClass =
    tone === 'dark'
      ? 'bg-ink text-white hover:bg-slate-900'
      : tone === 'accent'
      ? 'bg-sun text-ink hover:bg-amber-300'
      : tone === 'ghost'
      ? 'bg-transparent text-ink hover:bg-slate-100'
      : 'bg-white text-ink border border-slate-200 hover:border-slate-300'
  return (
    <button
      className={`rounded-2xl px-4 py-2 text-sm font-semibold transition ${toneClass} ${className}`}
      {...props}
    />
  )
}

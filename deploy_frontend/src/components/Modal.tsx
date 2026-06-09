import React from 'react'

export const Modal: React.FC<{ open: boolean; onClose?: () => void; children: React.ReactNode }> = ({
  open,
  onClose,
  children
}) => {
  if (!open) return null
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4">
      <div className="glass grid-card w-full max-w-lg p-6">
        {children}
        {onClose && (
          <button
            onClick={onClose}
            className="mt-4 text-xs text-slate-500 hover:text-slate-700"
          >
            Закрыть
          </button>
        )}
      </div>
    </div>
  )
}

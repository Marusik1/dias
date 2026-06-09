import React from 'react'

export const Drawer: React.FC<{ open: boolean; onClose: () => void; title: string; children: React.ReactNode }> = ({
  open,
  onClose,
  title,
  children
}) => {
  return (
    <div
      className={`fixed inset-0 z-40 ${
        open ? 'pointer-events-auto' : 'pointer-events-none'
      } transition`}
    >
      <div
        className={`absolute inset-0 bg-black/30 transition ${open ? 'opacity-100' : 'opacity-0'}`}
        onClick={onClose}
      />
      <div
        className={`absolute right-0 top-0 h-full w-full max-w-lg bg-white shadow-soft transition-transform ${
          open ? 'translate-x-0' : 'translate-x-full'
        }`}
      >
        <div className="flex items-center justify-between border-b border-slate-200 p-6">
          <h2 className="text-lg font-semibold">{title}</h2>
          <button onClick={onClose} className="text-sm text-slate-500">
            Закрыть
          </button>
        </div>
        <div className="h-[calc(100%-80px)] overflow-y-auto p-6">{children}</div>
      </div>
    </div>
  )
}

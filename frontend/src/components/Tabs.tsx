import React from 'react'

export const Tabs: React.FC<{
  tabs: { id: string; label: string }[]
  active: string
  onChange: (id: string) => void
}> = ({ tabs, active, onChange }) => {
  return (
    <div className="flex flex-wrap gap-2">
      {tabs.map((tab) => (
        <button
          key={tab.id}
          onClick={() => onChange(tab.id)}
          className={`rounded-full px-4 py-2 text-sm font-semibold transition ${
            active === tab.id ? 'bg-ink text-white' : 'bg-white text-ink border border-slate-200'
          }`}
        >
          {tab.label}
        </button>
      ))}
    </div>
  )
}

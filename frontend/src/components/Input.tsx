import React from 'react'

export const Input: React.FC<React.InputHTMLAttributes<HTMLInputElement>> = ({ className = '', ...props }) => (
  <input
    className={`w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm shadow-inset focus:border-slate-400 focus:outline-none ${className}`}
    {...props}
  />
)

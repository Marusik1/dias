import React from 'react'
import {
  ColumnDef,
  flexRender,
  getCoreRowModel,
  useReactTable
} from '@tanstack/react-table'

export function DataTable<T>({
  data,
  columns,
  onRowClick,
  rowClassName
}: {
  data: T[]
  columns: ColumnDef<T, any>[]
  onRowClick?: (row: T) => void
  rowClassName?: (row: T) => string
}) {
  const table = useReactTable({ data, columns, getCoreRowModel: getCoreRowModel() })

  return (
    <div className="max-w-full overflow-x-auto rounded-3xl border border-slate-200 bg-white">
      <div className="sm:hidden">
        <div className="divide-y divide-slate-100">
          {table.getRowModel().rows.map((row) => (
            <div
              key={row.id}
              onClick={() => onRowClick?.(row.original)}
              className={`p-4 transition ${rowClassName ? rowClassName(row.original) : ''}`}
            >
              <div className="space-y-2">
                {row.getVisibleCells().map((cell) => (
                  <div key={cell.id} className="flex items-start justify-between gap-4">
                    <div className="text-xs uppercase tracking-wide text-slate-400">
                      {flexRender(cell.column.columnDef.header, cell.getContext())}
                    </div>
                    <div className="text-sm text-slate-900">
                      {flexRender(cell.column.columnDef.cell, cell.getContext())}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          ))}
        </div>
      </div>
      <div className="hidden sm:block">
        <table className="min-w-full text-sm">
          <thead className="bg-slate-50 text-left text-slate-500">
            {table.getHeaderGroups().map((headerGroup) => (
              <tr key={headerGroup.id}>
                {headerGroup.headers.map((header) => (
                  <th key={header.id} className="px-4 py-3 font-semibold">
                    {header.isPlaceholder
                      ? null
                      : flexRender(header.column.columnDef.header, header.getContext())}
                  </th>
                ))}
              </tr>
            ))}
          </thead>
          <tbody>
            {table.getRowModel().rows.map((row) => (
              <tr
                key={row.id}
                onClick={() => onRowClick?.(row.original)}
                className={`border-t border-slate-100 transition hover:bg-slate-50 ${
                  rowClassName ? rowClassName(row.original) : ''
                }`}
              >
                {row.getVisibleCells().map((cell) => (
                  <td key={cell.id} className="px-4 py-3 align-top">
                    {flexRender(cell.column.columnDef.cell, cell.getContext())}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}

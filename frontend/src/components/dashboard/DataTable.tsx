import { ArrowDown, ArrowUp, ArrowUpDown, Columns3 } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { cellText } from '../../lib/cells'
import { cx } from '../../lib/format'
import type { ColumnMeta, Row } from '../../lib/types'
import { Button, Checkbox } from '../ui'

/** Rows of the current page with select checkboxes, sortable headers and change highlighting. */
export function DataTable({ rows, columns, selectable, selected, onToggle, onToggleAll, sort, direction, onSort,
  highlight, loading }:
  { rows: Row[]; columns: ColumnMeta[]; selectable: boolean; selected: ReadonlySet<string>;
    onToggle: (row: Row, checked: boolean) => void; onToggleAll: (checked: boolean) => void;
    sort: string; direction: 'asc' | 'desc'; onSort: (column: string) => void;
    highlight: ReadonlySet<string>; loading: boolean }) {
  const ticked = rows.filter((r) => selected.has(r._id)).length
  return (
    <div className={cx('overflow-x-auto', loading && 'opacity-60')} aria-busy={loading}>
      <table className="w-full border-collapse text-sm">
        <thead className="bg-paper text-left text-xs text-muted">
          <tr>
            {selectable && (
              <th scope="col" className="w-10 border-b border-rule px-3 py-2">
                <Checkbox aria-label="Select all rows on this page" checked={rows.length > 0 && ticked === rows.length}
                  indeterminate={ticked > 0 && ticked < rows.length} onChange={onToggleAll} disabled={!rows.length} />
              </th>
            )}
            {columns.map((c) => {
              const active = sort === c.name
              const Icon = active ? (direction === 'asc' ? ArrowUp : ArrowDown) : ArrowUpDown
              return (
                <th key={c.name} scope="col" className="border-b border-rule px-3 py-2 font-semibold whitespace-nowrap"
                  aria-sort={active ? (direction === 'asc' ? 'ascending' : 'descending') : 'none'}>
                  <button type="button" onClick={() => onSort(c.name)}
                    className={cx('inline-flex items-center gap-1 hover:text-ink', active && 'text-ink')}>
                    {c.label}
                    <Icon className={cx('size-3.5', !active && 'opacity-40')} aria-hidden />
                  </button>
                </th>
              )
            })}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => {
            const isSelected = selected.has(row._id)
            return (
              <tr key={row._id} data-row-id={row._id}
                className={cx('border-b border-rule last:border-0',
                  highlight.has(row._id) ? 'bg-bubble-soft' : isSelected ? 'bg-teal-soft/60' : 'hover:bg-paper/70')}>
                {selectable && (
                  <td className="px-3 py-2">
                    <Checkbox aria-label={`Select row ${row._id}`} checked={isSelected}
                      onChange={(checked) => onToggle(row, checked)} />
                  </td>
                )}
                {columns.map((c) => {
                  const value = cellText(row, c.name, c)
                  const long = value.length > 60
                  return (
                    <td key={c.name} title={long ? value : undefined}
                      className={cx('px-3 py-2 align-top', c.input === 'json' && 'font-mono text-xs',
                        (c.input === 'integer' || c.input === 'decimal') && 'tabular-nums',
                        value === '—' && 'text-muted')}>
                      {long ? `${value.slice(0, 60)}…` : value}
                    </td>
                  )
                })}
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}

/** Checkbox list that shows or hides table columns. */
export function ColumnPicker({ columns, hidden, onChange }:
  { columns: ColumnMeta[]; hidden: ReadonlySet<string>; onChange: (hidden: Set<string>) => void }) {
  const [open, setOpen] = useState(false)
  const ref = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!open) return
    const close = (e: MouseEvent) => ref.current && !ref.current.contains(e.target as Node) && setOpen(false)
    document.addEventListener('mousedown', close)
    return () => document.removeEventListener('mousedown', close)
  }, [open])
  return (
    <div ref={ref} className="relative">
      <Button variant="secondary" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
        <Columns3 className="size-4" aria-hidden /> Columns
        {hidden.size > 0 && <span className="text-xs text-muted">({columns.length - hidden.size}/{columns.length})</span>}
      </Button>
      {open && (
        <div role="group" aria-label="Visible columns"
          className="absolute right-0 z-20 mt-1 w-60 space-y-1.5 rounded-lg border border-rule bg-surface p-3 shadow-lg">
          {columns.map((c) => (
            <div key={c.name}>
              <Checkbox label={c.label} checked={!hidden.has(c.name)} onChange={(checked) => {
                const next = new Set(hidden)
                if (checked) next.delete(c.name)
                else if (next.size < columns.length - 1) next.add(c.name)
                onChange(next)
              }} />
            </div>
          ))}
        </div>
      )}
    </div>
  )
}

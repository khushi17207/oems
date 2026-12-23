import { useState } from 'react'
import type { ApiError } from '../../lib/api'
import { get } from '../../lib/api'
import { rowTitle } from '../../lib/cells'
import { useLoad } from '../../lib/hooks'
import type { Cell, ColumnMeta, Option, Row } from '../../lib/types'
import { Button, ErrorBanner, Field, Modal, RadioGroup, Select } from '../ui'
import { toApiValue, toFormValue, validate, type FormValue } from '../../lib/formValues'
import { ColumnInput } from './inputs'

const LISTED = 15

interface DialogProps {
  busy: boolean
  error: ApiError | null
  onClose: () => void
  onDismissError: () => void
}

/** Confirms a bulk delete and lists exactly which rows will go. */
export function DeleteDialog({ label, rows, columns, deletesWith, onConfirm, ...dialog }:
  DialogProps & { label: string; rows: Row[]; columns: ColumnMeta[]; deletesWith: string[]; onConfirm: () => void }) {
  return (
    <Modal open title={`Delete ${rows.length} ${label.toLowerCase()} row${rows.length === 1 ? '' : 's'}?`}
      onClose={dialog.onClose} footer={<>
        <Button variant="secondary" onClick={dialog.onClose}>Cancel</Button>
        <Button variant="danger" busy={dialog.busy} onClick={onConfirm}>Delete {rows.length}</Button>
      </>}>
      <div className="space-y-3 text-sm">
        <ErrorBanner error={dialog.error} onDismiss={dialog.onDismissError} />
        <p>All rows are deleted in one transaction. If MySQL blocks any one of them (for example a foreign key),
          nothing is deleted.</p>
        {deletesWith.length > 0 && (
          <p className="rounded-md border border-amber/30 bg-amber-soft px-3 py-2">
            Their rows in <strong>{deletesWith.join(', ')}</strong> are deleted with them (ON DELETE CASCADE).
          </p>
        )}
        <ul className="max-h-64 list-disc space-y-0.5 overflow-y-auto pl-5">
          {rows.slice(0, LISTED).map((r) => <li key={r._id}>{rowTitle(r, columns)}</li>)}
        </ul>
        {rows.length > LISTED && <p className="text-muted">…and {rows.length - LISTED} more.</p>}
      </div>
    </Modal>
  )
}

export interface PromoteRequest {
  to_year_id: number
  ids?: string[]
  from_year_id?: number
}

/** Moves ticked students, or a whole year (sp_promote_students), to another academic year. */
export function PromoteDialog({ ids, currentYear, onConfirm, ...dialog }:
  DialogProps & { ids: string[]; currentYear: string; onConfirm: (body: PromoteRequest) => void }) {
  const { data: years } = useLoad(() => get<Option[]>('/lookups/academic-years'), [])
  const [mode, setMode] = useState(ids.length ? 'ticked' : 'year')
  const [from, setFrom] = useState(currentYear)
  const [to, setTo] = useState('')
  const [problem, setProblem] = useState<string | null>(null)

  function confirm() {
    if (!to) return setProblem('Choose the year to move to.')
    if (mode === 'year' && !from) return setProblem('Choose the year to move from.')
    if (mode === 'year' && from === to) return setProblem('The two years must be different.')
    setProblem(null)
    onConfirm(mode === 'ticked' ? { to_year_id: Number(to), ids } : { to_year_id: Number(to), from_year_id: Number(from) })
  }

  const yearSelect = (label: string, value: string, onChange: (v: string) => void) => (
    <Field label={label}>
      <Select aria-label={label} value={value} onChange={(e) => onChange(e.target.value)}>
        <option value="" disabled>Choose…</option>
        {(years ?? []).map((y) => <option key={y.value} value={String(y.value)}>{y.label}</option>)}
      </Select>
    </Field>
  )

  return (
    <Modal open title="Promote students" onClose={dialog.onClose} footer={<>
      <Button variant="secondary" onClick={dialog.onClose}>Cancel</Button>
      <Button busy={dialog.busy} onClick={confirm}>Move students</Button>
    </>}>
      <div className="space-y-4 text-sm">
        <ErrorBanner error={dialog.error} onDismiss={dialog.onDismissError} />
        <Field label="Which students" group>
          <RadioGroup name="promote-mode" value={mode} onChange={setMode} choices={[
            ...(ids.length ? [{ value: 'ticked', label: `The ${ids.length} ticked student${ids.length === 1 ? '' : 's'}` }] : []),
            { value: 'year', label: 'Every student in a year' },
          ]} />
        </Field>
        {mode === 'year' && yearSelect('Move from year', from, setFrom)}
        {yearSelect('Move to year', to, setTo)}
        <p className="text-xs text-muted">
          {mode === 'year'
            ? 'Runs CALL sp_promote_students(from, to, @moved) — one transaction inside the procedure.'
            : 'Runs one UPDATE student SET year_id = … WHERE student_id IN (…) in a transaction.'}
        </p>
        {problem && <p role="alert" className="text-sm font-medium text-danger">{problem}</p>}
      </div>
    </Modal>
  )
}

/** Sets one column to one value on every ticked row, in a single transaction. */
export function BulkEditDialog({ columns, count, onConfirm, ...dialog }:
  DialogProps & { columns: ColumnMeta[]; count: number; onConfirm: (column: string, value: Cell) => void }) {
  const [name, setName] = useState(columns[0]?.name ?? '')
  const column = columns.find((c) => c.name === name)
  const [value, setValue] = useState<FormValue>(column ? toFormValue(column, null) : '')
  const [problem, setProblem] = useState<string | undefined>()

  function pick(next: string) {
    setName(next)
    const col = columns.find((c) => c.name === next)
    setValue(col ? toFormValue(col, null) : '')
    setProblem(undefined)
  }

  function confirm() {
    if (!column) return
    const error = validate({ ...column, required: !column.nullable }, value, false)
    setProblem(error)
    if (!error) onConfirm(column.name, toApiValue(column, value))
  }

  return (
    <Modal open title={`Bulk edit ${count} row${count === 1 ? '' : 's'}`} onClose={dialog.onClose} footer={<>
      <Button variant="secondary" onClick={dialog.onClose}>Cancel</Button>
      <Button busy={dialog.busy} onClick={confirm} disabled={!column}>Apply to {count}</Button>
    </>}>
      <div className="space-y-4 text-sm">
        <ErrorBanner error={dialog.error} onDismiss={dialog.onDismissError} />
        <Field label="Column">
          <Select aria-label="Column" value={name} onChange={(e) => pick(e.target.value)}>
            {columns.map((c) => <option key={c.name} value={c.name}>{c.label}</option>)}
          </Select>
        </Field>
        {column && (
          column.input === 'boolean' ? (
            <ColumnInput key={column.name} column={column} value={value} onChange={setValue} idPrefix="bulk" />
          ) : (
            <Field label="New value" hint={column.nullable ? 'Leave empty to set NULL.' : column.note}
              error={problem} group={column.input === 'enum'}>
              <ColumnInput key={column.name} column={column} value={value} onChange={setValue} idPrefix="bulk" />
            </Field>
          )
        )}
        <p className="text-xs text-muted">One UPDATE … WHERE key IN (…) inside one transaction; triggers run for every row.</p>
      </div>
    </Modal>
  )
}

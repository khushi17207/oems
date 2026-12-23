import { useState } from 'react'
import { get, qs } from '../../lib/api'
import { MAX_RADIOS, type FormValue } from '../../lib/formValues'
import { useDebounced, useLoad } from '../../lib/hooks'
import type { ColumnMeta, OptionsPage } from '../../lib/types'
import { Checkbox, Input, RadioGroup, Select, Textarea, type Choice } from '../ui'

/** A dropdown whose options are rows of another entity (/entities/{entity}/options). */
export function FkSelect({ entity, value, onChange, emptyLabel, label, disabled }:
  { entity: string; value: string; onChange: (value: string) => void; emptyLabel: string | null; label: string;
    disabled?: boolean }) {
  const [search, setSearch] = useState('')
  const term = useDebounced(search)
  const { data, loading } = useLoad(
    () => get<OptionsPage>(`/entities/${entity}/options${qs({ search: term, ids: value ? [value] : [] })}`),
    [entity, term, value],
  )
  const items = data?.items ?? []
  const searchable = Boolean(data && (data.total > items.length || term))
  return (
    <div className="flex min-w-0 flex-col gap-1.5">
      {searchable && (
        <Input type="search" value={search} onChange={(e) => setSearch(e.target.value)} disabled={disabled}
          placeholder={`Search ${data?.total.toLocaleString()} ${label.toLowerCase()}…`}
          aria-label={`Search ${label}`} className="py-1.5" />
      )}
      <Select aria-label={label} value={value} disabled={disabled || (loading && !data)}
        onChange={(e) => onChange(e.target.value)}>
        {emptyLabel !== null && <option value="">{emptyLabel}</option>}
        {emptyLabel === null && !value && <option value="" disabled>Choose…</option>}
        {items.map((o) => <option key={String(o.value)} value={String(o.value)}>{o.label}</option>)}
      </Select>
      {searchable && data && (
        <span className="text-xs text-muted">Showing {items.length} of {data.total.toLocaleString()}</span>
      )}
    </div>
  )
}

/** Radio buttons for a short choice list, a dropdown for a long one. */
export function ChoiceInput({ name, label, choices, value, onChange, disabled }:
  { name: string; label: string; choices: Choice[]; value: string; onChange: (value: string) => void;
    disabled?: boolean }) {
  if (choices.filter((c) => c.value !== '').length <= MAX_RADIOS) {
    return <RadioGroup name={name} choices={choices} value={value} onChange={onChange} disabled={disabled} />
  }
  return (
    <Select aria-label={label} value={value} onChange={(e) => onChange(e.target.value)} disabled={disabled}>
      {choices.map((c) => <option key={c.value} value={c.value}>{c.label}</option>)}
    </Select>
  )
}

/** One generated form control, chosen from the column's metadata (information_schema). */
export function ColumnInput({ column, value, onChange, idPrefix, disabled, editing }:
  { column: ColumnMeta; value: FormValue; onChange: (value: FormValue) => void; idPrefix: string;
    disabled?: boolean; editing?: boolean }) {
  const text = typeof value === 'string' ? value : ''
  const name = `${idPrefix}-${column.name}`
  switch (column.input) {
    case 'boolean':
      return <Checkbox checked={value === true} onChange={onChange} label={column.label} disabled={disabled} />
    case 'enum': {
      const choices: Choice[] = column.enum_values.map((v) => ({ value: v, label: v }))
      if (column.nullable) choices.unshift({ value: '', label: '(none)' })
      return <ChoiceInput name={name} label={column.label} choices={choices} value={text} onChange={onChange}
        disabled={disabled} />
    }
    case 'fk':
      return column.fk ? (
        <FkSelect entity={column.fk.entity} label={column.label} value={text} onChange={onChange}
          emptyLabel={column.nullable ? '(none)' : null} disabled={disabled} />
      ) : null
    case 'textarea':
    case 'json':
      return <Textarea aria-label={column.label} rows={column.input === 'json' ? 4 : 3} value={text}
        maxLength={column.max_length ?? undefined} disabled={disabled}
        className={column.input === 'json' ? 'font-mono' : undefined} onChange={(e) => onChange(e.target.value)} />
    case 'password':
      return <Input aria-label={column.label} type="password" autoComplete="new-password" value={text}
        placeholder={editing ? 'Leave empty to keep the current password' : undefined}
        disabled={disabled} onChange={(e) => onChange(e.target.value)} />
    default:
      return <Input aria-label={column.label} type={inputType(column)} value={text} disabled={disabled}
        step={column.input === 'decimal' ? 'any' : undefined} maxLength={column.max_length ?? undefined}
        onChange={(e) => onChange(e.target.value)} />
  }
}

function inputType(column: ColumnMeta): string {
  switch (column.input) {
    case 'integer':
    case 'decimal':
      return 'number'
    case 'datetime':
      return 'datetime-local'
    case 'date':
      return 'date'
    default:
      return 'text'
  }
}

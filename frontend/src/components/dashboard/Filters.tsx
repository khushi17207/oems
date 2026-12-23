import { get } from '../../lib/api'
import { useLoad } from '../../lib/hooks'
import type { Cell, EntitySchema, FilterMeta } from '../../lib/types'
import { Field, type Choice } from '../ui'
import { ChoiceInput, FkSelect } from './inputs'

const ALL: Choice = { value: '', label: 'All' }

function DistinctFilter({ entity, filter, value, onChange }:
  { entity: string; filter: FilterMeta; value: string; onChange: (value: string) => void }) {
  const { data } = useLoad(() => get<Cell[]>(`/entities/${entity}/distinct/${filter.column}`), [entity, filter.column])
  const choices = [ALL, ...(data ?? []).map((v) => ({ value: String(v), label: String(v) }))]
  return <ChoiceInput name={`filter-${filter.column}`} label={filter.label} choices={choices} value={value}
    onChange={onChange} />
}

/** One control per filter the registry declares: ENUM radios, FK dropdown, or distinct values. */
export function Filters({ schema, values, onChange }:
  { schema: EntitySchema; values: Record<string, string>; onChange: (column: string, value: string) => void }) {
  if (schema.filters.length === 0) return null
  return (
    <div className="flex flex-wrap items-start gap-x-8 gap-y-3">
      {schema.filters.map((filter) => {
        const value = values[filter.column] ?? ''
        const change = (v: string) => onChange(filter.column, v)
        const column = schema.columns.find((c) => c.name === filter.column)
        let control
        if (filter.kind === 'fk' && column?.fk) {
          control = <FkSelect entity={column.fk.entity} label={filter.label} value={value} onChange={change}
            emptyLabel={`All ${column.fk.label.toLowerCase()}`} />
        } else if (filter.kind === 'enum' && column) {
          control = <ChoiceInput name={`filter-${filter.column}`} label={filter.label} value={value} onChange={change}
            choices={[ALL, ...column.enum_values.map((v) => ({ value: v, label: v }))]} />
        } else {
          control = <DistinctFilter entity={schema.entity} filter={filter} value={value} onChange={change} />
        }
        return (
          <div key={filter.column} className="min-w-48">
            <Field label={filter.label} group={filter.kind !== 'fk'}>{control}</Field>
          </div>
        )
      })}
    </div>
  )
}

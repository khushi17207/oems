import { toLocalInput } from './format'
import type { Cell, ColumnMeta } from './types'

/** Above this many ENUM values a dropdown is used instead of radio buttons. */
export const MAX_RADIOS = 4

/** The value a form keeps for each column: text for most inputs, boolean for checkboxes. */
export type FormValue = string | boolean

/** Database value -> form value. */
export function toFormValue(column: ColumnMeta, value: Cell | undefined): FormValue {
  if (column.input === 'boolean') return Boolean(value)
  if (value === null || value === undefined) return ''
  if (column.input === 'datetime') return toLocalInput(String(value))
  if (column.input === 'date') return String(value).slice(0, 10)
  if (column.input === 'json') return JSON.stringify(value, null, 2)
  return String(value)
}

/** Form value -> JSON sent to the API (the backend converts and validates again). */
export function toApiValue(column: ColumnMeta, value: FormValue): Cell {
  if (typeof value === 'boolean') return value
  const trimmed = column.input === 'password' ? value : value.trim()
  if (trimmed === '') return null
  switch (column.input) {
    case 'integer':
    case 'decimal':
      return Number(trimmed)
    case 'fk':
      return /^\d+$/.test(trimmed) ? Number(trimmed) : trimmed
    case 'datetime':
      return trimmed.length === 16 ? `${trimmed.replace('T', ' ')}:00` : trimmed.replace('T', ' ')
    case 'json':
      return JSON.parse(trimmed) as Cell
    default:
      return trimmed
  }
}

/** Client-side checks that mirror the column definition; MySQL still has the final word. */
export function validate(column: ColumnMeta, value: FormValue, editing: boolean): string | undefined {
  if (typeof value === 'boolean') return undefined
  const trimmed = value.trim()
  if (trimmed === '') {
    if (column.input === 'password') return editing ? undefined : 'Required.'
    return column.required ? 'Required.' : undefined
  }
  if (column.max_length && trimmed.length > column.max_length) return `At most ${column.max_length} characters.`
  if (column.input === 'integer' && !/^-?\d+$/.test(trimmed)) return 'Enter a whole number.'
  if (column.input === 'decimal' && Number.isNaN(Number(trimmed))) return 'Enter a number.'
  if (column.input === 'json') {
    try {
      JSON.parse(trimmed)
    } catch {
      return 'Enter valid JSON.'
    }
  }
  return undefined
}

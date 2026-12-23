import { fmtDate, fmtNumber } from './format'
import type { Cell, ColumnMeta, Row } from './types'

/** Plain-text rendering of one cell, used by the table, dialogs and the CSV export. */
export function cellText(row: Row | Record<string, Cell>, column: string, meta?: ColumnMeta): string {
  const value = row[column]
  const label = (row as Row)._labels?.[column]
  if (value === null || value === undefined) return '—'
  if (label) return label
  if (meta?.input === 'boolean') return value ? 'Yes' : 'No'
  if (meta?.input === 'datetime' || meta?.input === 'date') return fmtDate(String(value))
  if (meta?.input === 'decimal') return fmtNumber(value as number)
  if (typeof value === 'object') return JSON.stringify(value)
  return String(value)
}

/** A short human description of a row: its primary key plus the first text column. */
export function rowTitle(row: Row, columns: ColumnMeta[]): string {
  const text = columns.find((c) => !c.primary_key && !c.fk && (c.input === 'text' || c.input === 'textarea'))
  const name = text ? cellText(row, text.name, text) : ''
  return name && name !== '—' ? `#${row._id} · ${name}` : `#${row._id}`
}

function csvField(value: string): string {
  return /[",\n\r]/.test(value) ? `"${value.replaceAll('"', '""')}"` : value
}

export function toCsv(rows: Row[], columns: ColumnMeta[]): string {
  const header = columns.map((c) => csvField(c.label)).join(',')
  const body = rows.map((r) => columns.map((c) => {
    const text = cellText(r, c.name, c)
    return csvField(text === '—' ? '' : text)
  }).join(','))
  return [header, ...body].join('\r\n')
}

export function downloadText(filename: string, content: string, type = 'text/csv;charset=utf-8') {
  const url = URL.createObjectURL(new Blob(['﻿', content], { type }))
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  a.click()
  URL.revokeObjectURL(url)
}

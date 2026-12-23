import { ChevronRight, X } from 'lucide-react'
import type { ReactNode } from 'react'
import type { Cell, OperationReport as Report } from '../../lib/types'

function Section({ title, count, open, children }: { title: string; count: number; open?: boolean; children: ReactNode }) {
  return (
    <details open={open} className="group border-t border-rule first:border-0">
      <summary className="flex cursor-pointer list-none items-center gap-2 px-4 py-2.5 text-sm font-semibold">
        <ChevronRight className="size-4 transition-transform group-open:rotate-90" aria-hidden />
        {title} <span className="text-xs font-normal text-muted">({count})</span>
      </summary>
      <div className="space-y-3 px-4 pb-4">{children}</div>
    </details>
  )
}

/** Small read-only grid for rows returned by the API (stored rows, audit rows, trigger effects). */
function MiniTable({ rows }: { rows: Record<string, Cell | undefined>[] }) {
  if (rows.length === 0) return <p className="text-sm text-muted">No rows.</p>
  const keys = Object.keys(rows[0]).filter((k) => !k.startsWith('_'))
  const show = (v: Cell | undefined) => (v === null || v === undefined ? 'NULL' : typeof v === 'object' ? JSON.stringify(v) : String(v))
  return (
    <div className="overflow-x-auto rounded-md border border-rule">
      <table className="w-full text-xs">
        <thead className="bg-paper text-left text-muted">
          <tr>{keys.map((k) => <th key={k} className="px-2 py-1.5 font-semibold whitespace-nowrap">{k}</th>)}</tr>
        </thead>
        <tbody className="font-mono">
          {rows.map((r, i) => (
            <tr key={i} className="border-t border-rule">
              {keys.map((k) => <td key={k} className="max-w-72 truncate px-2 py-1.5" title={show(r[k])}>{show(r[k])}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function SqlBlock({ sql, params }: { sql: string; params: Record<string, Cell> }) {
  const entries = Object.entries(params)
  return (
    <div className="rounded-md bg-ink text-white">
      <pre className="sql overflow-x-auto px-3 py-2 whitespace-pre-wrap">{sql}</pre>
      {entries.length > 0 && (
        <div className="border-t border-white/15 px-3 py-1.5 font-mono text-xs text-white/75">
          {entries.map(([k, v]) => <span key={k} className="mr-3">:{k} = {v === null ? 'NULL' : JSON.stringify(v)}</span>)}
        </div>
      )}
    </div>
  )
}

/** What the last write did: SQL executed (with bound parameters), stored rows and trigger activity. */
export function OperationReport({ report, onClose }: { report: Report; onClose: () => void }) {
  const triggerCount = report.audit_total + report.trigger_effects.reduce((n, e) => n + e.rows.length, 0)
  return (
    <section aria-label="Last operation" className="rounded-lg border border-rule bg-surface">
      <header className="flex items-center justify-between gap-2 border-b border-rule px-4 py-2.5">
        <h2 className="text-sm font-semibold">
          Last operation: <span className="font-mono">{report.action}</span> on {report.entity} ·{' '}
          {report.affected_rows} row{report.affected_rows === 1 ? '' : 's'} affected
        </h2>
        <button type="button" onClick={onClose} aria-label="Close report" className="rounded p-1 hover:bg-ink/5">
          <X className="size-4" />
        </button>
      </header>
      <Section title="SQL executed" count={report.statements.length}>
        {report.statements.map((s, i) => (
          <div key={i}>
            <SqlBlock sql={s.sql} params={s.params} />
            <p className="mt-1 text-xs text-muted">{s.rows} row{s.rows === 1 ? '' : 's'} matched</p>
          </div>
        ))}
      </Section>
      {report.stored_rows.length > 0 && (
        <Section title="Stored row (after triggers)" count={report.stored_rows.length}>
          <MiniTable rows={report.stored_rows} />
        </Section>
      )}
      <Section title="Trigger activity" count={triggerCount} open={triggerCount > 0}>
        {report.audit_rows.length > 0 && (
          <div>
            <p className="mb-1 text-xs text-muted">
              Audit rows written by AFTER triggers
              {report.audit_total > report.audit_rows.length && ` (first ${report.audit_rows.length} of ${report.audit_total})`}
            </p>
            <MiniTable rows={report.audit_rows} />
          </div>
        )}
        {report.trigger_effects.map((e) => (
          <div key={e.label}>
            <p className="mb-1 text-xs text-muted">{e.label} <span className="font-mono">({e.table})</span></p>
            <MiniTable rows={e.rows} />
          </div>
        ))}
        {triggerCount === 0 && <p className="text-sm text-muted">No audit rows or side effects for this table.</p>}
      </Section>
    </section>
  )
}

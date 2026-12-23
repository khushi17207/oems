import { History } from 'lucide-react'
import { get } from '../../lib/api'
import { fmtDate } from '../../lib/format'
import { useLoad } from '../../lib/hooks'
import type { RecentChange } from '../../lib/types'
import { ErrorBanner } from '../ui'

const LIMIT = 25

/** Latest rows of the audit tables (filled only by AFTER triggers). */
export function RecentChanges({ version }: { version: number }) {
  const { data, error, reload } = useLoad(() => get<RecentChange[]>(`/recent-changes?limit=${LIMIT}`), [version])
  return (
    <aside aria-label="Recent changes" className="rounded-lg border border-rule bg-surface">
      <div className="border-b border-rule px-4 py-2.5">
        <h2 className="flex items-center gap-2 text-sm font-semibold">
          <History className="size-4" aria-hidden /> Recent changes
        </h2>
        <p className="text-xs text-muted">audit triggers and sign-ins</p>
      </div>
      {error && <div className="p-3"><ErrorBanner error={error} onRetry={reload} /></div>}
      <ol className="max-h-[32rem] divide-y divide-rule overflow-y-auto">
        {(data ?? []).map((c) => (
          <li key={`${c.entity}-${c.audit_id}`} className="px-4 py-2 text-sm">
            <div className="flex items-baseline justify-between gap-2">
              <span className="font-semibold">{c.action}</span>
              <time className="text-xs text-muted" dateTime={c.changed_at}>{fmtDate(c.changed_at)}</time>
            </div>
            <div className="truncate">{c.entity}{c.row_id !== null ? ` #${c.row_id}` : ''}{c.label ? ` · ${c.label}` : ''}</div>
            {c.changed_columns && <div className="truncate font-mono text-xs text-muted">{c.changed_columns}</div>}
          </li>
        ))}
        {data && data.length === 0 && <li className="px-4 py-3 text-sm text-muted">No changes recorded yet.</li>}
      </ol>
    </aside>
  )
}

import { cx, fmtDate, fmtNumber } from '../../lib/format'
import type { Cell, Summary } from '../../lib/types'

function humanize(name: string): string {
  const text = name.replaceAll('_', ' ')
  return text.charAt(0).toUpperCase() + text.slice(1)
}

function show(value: Cell): string {
  if (value === null || value === undefined) return '—'
  if (typeof value === 'number') return fmtNumber(value)
  return /^\d{4}-\d{2}-\d{2} \d{2}:\d{2}/.test(String(value)) ? fmtDate(String(value)) : String(value)
}

/**
 * Cards built from the entity's summary view (e.g. year_summary_view). When the view carries the
 * entity's filter column, a card click filters the table to that group.
 */
export function SummaryStrip({ summary, active, onPick }:
  { summary: Summary; active: string | undefined; onPick: (value: string) => void }) {
  if (summary.rows.length === 0) return null
  return (
    <section aria-label={summary.title}>
      <h2 className="mb-2 text-sm font-semibold text-muted">
        {summary.title} <span className="font-mono text-xs font-normal">({summary.view})</span>
      </h2>
      <div className="grid gap-3 [grid-template-columns:repeat(auto-fill,minmax(13rem,1fr))]">
        {summary.rows.map((row, i) => {
          const key = summary.filter_column ? String(row[summary.filter_column]) : String(i)
          const selected = summary.filter_column !== null && active === key
          const title = summary.label_columns.map((c) => show(row[c])).join(' · ')
          const body = (
            <>
              <div className="font-semibold">{title}</div>
              <dl className="mt-1.5 grid grid-cols-[1fr_auto] gap-x-3 gap-y-0.5 text-xs">
                {summary.metric_columns.map((m) => (
                  <div key={m} className="contents">
                    <dt className="text-muted">{humanize(m)}</dt>
                    <dd className="text-right font-semibold tabular-nums">{show(row[m])}</dd>
                  </div>
                ))}
              </dl>
            </>
          )
          const classes = cx('rounded-lg border bg-surface px-3.5 py-2.5 text-left text-sm',
            selected ? 'border-teal ring-2 ring-teal/25' : 'border-rule')
          return summary.filter_column ? (
            <button key={key} type="button" aria-pressed={selected} className={cx(classes, 'hover:border-ink/40')}
              onClick={() => onPick(selected ? '' : key)}>{body}</button>
          ) : (
            <div key={key} className={classes}>{body}</div>
          )
        })}
      </div>
    </section>
  )
}

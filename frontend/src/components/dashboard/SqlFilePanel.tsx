import { FileCode2, Upload } from 'lucide-react'
import { useState } from 'react'
import type { ApiError } from '../../lib/api'
import { get } from '../../lib/api'
import { fmtDate } from '../../lib/format'
import { useLoad } from '../../lib/hooks'
import type { SqlFileInfo } from '../../lib/types'
import { Button, ErrorBanner, Modal } from '../ui'

/**
 * The entity's editable SQL data file (e.g. database/students.sql). The dashboard rewrites it after
 * every change; after editing it by hand, "Load file into database" applies the edits to the table.
 */
export function SqlFilePanel({ entity, version, busy, error, onLoad, onDismissError }:
  { entity: string; version: number; busy: boolean; error: ApiError | null; onLoad: () => void;
    onDismissError: () => void }) {
  const file = useLoad(() => get<SqlFileInfo>(`/sql-files/${entity}`), [entity, version])
  const [confirming, setConfirming] = useState(false)
  const info = file.data
  const rows = info ? info.content.split('\n').filter((l) => l.startsWith(' (')).length : 0

  return (
    <section aria-label="SQL file" className="rounded-lg border border-rule bg-surface">
      <header className="flex flex-wrap items-center justify-between gap-3 border-b border-rule px-4 py-3">
        <div className="min-w-0">
          <h2 className="flex items-center gap-2 font-semibold">
            <FileCode2 className="size-4" aria-hidden /> SQL file <span className="font-mono text-sm">{info?.file}</span>
          </h2>
          <p className="text-xs text-muted">
            Kept in step with the table: rewritten after every change made here{info &&
              <> · last written {fmtDate(info.updated_at)} · {rows} row{rows === 1 ? '' : 's'}</>}
          </p>
          {info && <p className="truncate font-mono text-xs text-muted" title={info.path}>{info.path}</p>}
        </div>
        <div className="flex gap-2">
          <Button variant="secondary" onClick={file.reload}>Re-read file</Button>
          <Button onClick={() => { onDismissError(); setConfirming(true) }} disabled={!info}>
            <Upload className="size-4" aria-hidden /> Load file into database
          </Button>
        </div>
      </header>
      <div className="space-y-2 px-4 py-3">
        <ErrorBanner error={file.error} onRetry={file.reload} />
        {!confirming && <ErrorBanner error={error} onDismiss={onDismissError} />}
        <details open>
          <summary className="cursor-pointer text-sm font-medium">File contents</summary>
          <pre className="sql mt-2 max-h-80 overflow-auto rounded bg-paper p-3 text-xs whitespace-pre">{info?.content}</pre>
        </details>
        <details>
          <summary className="cursor-pointer text-sm font-medium">
            Statement log <span className="font-mono text-xs text-muted">database/{info?.log_file}</span>
          </summary>
          <pre className="sql mt-2 max-h-80 overflow-auto rounded bg-paper p-3 text-xs whitespace-pre">
            {info?.log_tail || 'No statements yet: every insert, update and delete made on the dashboard is added here.'}
          </pre>
        </details>
      </div>

      {confirming && (
        <Modal open title={`Load ${info?.file} into the database?`} onClose={() => setConfirming(false)} footer={<>
          <Button variant="secondary" onClick={() => setConfirming(false)}>Cancel</Button>
          <Button busy={busy} onClick={() => { onLoad(); setConfirming(false) }}>Load file</Button>
        </>}>
          <div className="space-y-2 text-sm">
            <p>The table is made to match the file, in one transaction:</p>
            <ul className="list-disc space-y-0.5 pl-5">
              <li>rows that are in the table but not in the file are <strong>deleted</strong>;</li>
              <li>rows whose values differ are <strong>updated</strong>;</li>
              <li>rows that are only in the file are <strong>inserted</strong>.</li>
            </ul>
            <p className="text-muted">Constraints and triggers check every row; if one is refused, nothing changes.</p>
          </div>
        </Modal>
      )}
    </section>
  )
}

import { ArrowUpRight, Download, Pencil, PencilRuler, Plus, Search, Trash2 } from 'lucide-react'
import { useCallback, useEffect, useMemo, useState } from 'react'
import { ColumnPicker, DataTable } from '../components/dashboard/DataTable'
import { BulkEditDialog, DeleteDialog, PromoteDialog, type PromoteRequest } from '../components/dashboard/Dialogs'
import { Filters } from '../components/dashboard/Filters'
import { OperationReport } from '../components/dashboard/OperationReport'
import { RecentChanges } from '../components/dashboard/RecentChanges'
import { RecordForm } from '../components/dashboard/RecordForm'
import { SqlFilePanel } from '../components/dashboard/SqlFilePanel'
import { SummaryStrip } from '../components/dashboard/SummaryStrip'
import { useDashboardUrl, type DashboardUrl, type SetDashboardUrl } from '../components/dashboard/useDashboardUrl'
import { TopBar } from '../components/TopBar'
import { Button, Empty, ErrorBanner, Input, Pagination, Select, Spinner, useToast } from '../components/ui'
import { del, get, post, put, qs } from '../lib/api'
import { downloadText, toCsv } from '../lib/cells'
import { useAction, useDebounced, useLoad } from '../lib/hooks'
import type { Cell, EntityInfo, EntitySchema, OperationReport as Report, Row, RowsPage, Summary } from '../lib/types'

type Dialog = { kind: 'form'; row: Row | null } | { kind: 'delete' } | { kind: 'promote' } | { kind: 'bulk' } | null

const HIGHLIGHT_MS = 6000
const NO_ROWS: ReadonlyMap<string, Row> = new Map()

const VERBS: Record<Report['action'], string> = {
  insert: 'Inserted', update: 'Updated', delete: 'Deleted', bulk_update: 'Updated', promote: 'Moved',
  load: 'Applied',
}

function groupBy(entities: EntityInfo[]): [string, EntityInfo[]][] {
  const groups = new Map<string, EntityInfo[]>()
  for (const e of entities) groups.set(e.group, [...(groups.get(e.group) ?? []), e])
  return [...groups]
}

export default function Dashboard() {
  const [url, setUrl] = useDashboardUrl()
  const entities = useLoad(() => get<EntityInfo[]>('/entities'), [])
  const info = entities.data?.find((e) => e.name === url.entity) ?? entities.data?.[0] ?? null
  const [version, setVersion] = useState(0)
  const refresh = useCallback(() => setVersion((v) => v + 1), [])

  return (
    <div className="min-h-screen">
      <TopBar />

      <main className="mx-auto grid max-w-[110rem] gap-5 px-4 py-5 sm:px-6 xl:grid-cols-[minmax(0,1fr)_20rem]">
        <div className="min-w-0 space-y-4">
          <ErrorBanner error={entities.error} onRetry={entities.reload} />
          {entities.loading && !entities.data && <Spinner label="Loading tables" />}
          {info && entities.data && (
            <EntityView key={info.name} info={info} entities={entities.data} url={url} setUrl={setUrl}
              version={version} onChanged={refresh} />
          )}
        </div>
        <RecentChanges version={version} />
      </main>
    </div>
  )
}

/** Everything for one entity. Keyed by entity name, so its local state starts fresh on every switch. */
function EntityView({ info, entities, url, setUrl, version, onChanged }:
  { info: EntityInfo; entities: EntityInfo[]; url: DashboardUrl; setUrl: SetDashboardUrl; version: number;
    onChanged: () => void }) {
  const toast = useToast()
  const name = info.name
  const schema = useLoad(() => get<EntitySchema>(`/entities/${name}/schema`), [name])
  const filterKey = JSON.stringify(url.filters)
  const rows = useLoad(() => get<RowsPage>(`/entities/${name}/rows${qs({
    ...Object.fromEntries(Object.entries(url.filters).map(([k, v]) => [`f.${k}`, v])),
    search: url.search, sort: url.sort, direction: url.direction, page: url.page, page_size: url.pageSize,
  })}`), [name, filterKey, url.search, url.sort, url.direction, url.page, url.pageSize, version])
  const summary = useLoad(() => (info.has_summary ? get<Summary | null>(`/entities/${name}/summary`)
    : Promise.resolve(null)), [name, info.has_summary, version])

  // The selection belongs to one filter + search combination; changing either drops it.
  const scope = `${filterKey}|${url.search}`
  const [selection, setSelection] = useState<{ scope: string; rows: ReadonlyMap<string, Row> }>(
    { scope, rows: NO_ROWS })
  const selected = selection.scope === scope ? selection.rows : NO_ROWS
  const setSelected = (update: (current: ReadonlyMap<string, Row>) => ReadonlyMap<string, Row>) =>
    setSelection((s) => ({ scope, rows: update(s.scope === scope ? s.rows : NO_ROWS) }))

  const [hiddenColumns, setHiddenColumns] = useState<Set<string>>(new Set())
  const [highlight, setHighlight] = useState<ReadonlySet<string>>(new Set())
  const [dialog, setDialog] = useState<Dialog>(null)
  const [report, setReport] = useState<Report | null>(null)
  useEffect(() => {
    if (highlight.size === 0) return
    const id = setTimeout(() => setHighlight(new Set()), HIGHLIGHT_MS)
    return () => clearTimeout(id)
  }, [highlight])

  const [searchText, setSearchText] = useState(url.search)
  const debouncedSearch = useDebounced(searchText, 350)
  useEffect(() => {
    if (debouncedSearch !== url.search) setUrl({ search: debouncedSearch })
  }, [debouncedSearch]) // eslint-disable-line react-hooks/exhaustive-deps

  function applied(result: Report) {
    setReport(result)
    setHighlight(new Set(result.changed_ids))
    const noun = result.affected_rows === 1 ? 'row' : 'rows'
    toast('success', `${VERBS[result.action]} ${result.affected_rows} ${noun} in ${result.entity}.`)
    setDialog(null)
    if (result.action === 'delete') setSelected(() => NO_ROWS)
    else setSelected((current) => new Map([...current].filter(([id]) => result.changed_ids.includes(id))))
    onChanged()
    return result
  }
  const write = useAction(async (request: () => Promise<Report>) => applied(await request()))
  // the SQL-file load has its own busy/error state, so its errors never show inside a dialog (and vice versa)
  const loadFile = useAction(async () => applied(await post<Report>(`/sql-files/${name}/load`)))
  const closeDialog = () => {
    setDialog(null)
    write.setError(null)
  }
  const openDialog = (next: Exclude<Dialog, null>) => {
    write.setError(null)
    setDialog(next)
  }

  const s = schema.data
  const columns = useMemo(() => (s ? s.columns.filter((c) => !c.write_only) : []), [s])
  const visibleColumns = columns.filter((c) => !hiddenColumns.has(c.name))
  const bulkColumns = columns.filter((c) => !c.auto && !c.readonly && !c.primary_key && c.input !== 'json')
  const page = rows.data
  const canWrite = info.can_write
  const ticked = [...selected.values()]
  const ids = [...selected.keys()]

  function toggleRow(row: Row, checked: boolean) {
    setSelected((current) => {
      const next = new Map(current)
      if (checked) next.set(row._id, row)
      else next.delete(row._id)
      return next
    })
  }
  function toggleAll(checked: boolean) {
    setSelected((current) => {
      const next = new Map(current)
      for (const row of page?.rows ?? []) {
        if (checked) next.set(row._id, row)
        else next.delete(row._id)
      }
      return next
    })
  }
  function sortBy(column: string) {
    const same = page?.sort === column
    setUrl({ sort: column, direction: same && page?.direction === 'asc' ? 'desc' : 'asc' })
  }
  function setFilter(column: string, value: string) {
    setUrl({ filters: { ...url.filters, [column]: value } })
  }
  function exportCsv() {
    if (!page) return
    downloadText(`${name}-page-${page.page}.csv`, toCsv(page.rows, visibleColumns))
  }

  const submitForm = (row: Row | null) => (values: Record<string, Cell>) => write.run(() => (row
    ? put<Report>(`/entities/${name}/rows/${encodeURIComponent(row._id)}`, { values })
    : post<Report>(`/entities/${name}/rows`, { values })))

  return (
    <>
      <div className="flex flex-wrap items-end gap-4 rounded-lg border border-rule bg-surface p-4">
        <label className="text-sm">
          <span className="mb-1 block font-medium">Manage</span>
          <Select aria-label="Manage" className="min-w-64" value={name}
            onChange={(e) => setUrl({ entity: e.target.value })}>
            {groupBy(entities).map(([group, list]) => (
              <optgroup key={group} label={group}>
                {list.map((e) => <option key={e.name} value={e.name}>{e.label}</option>)}
              </optgroup>
            ))}
          </Select>
        </label>
        {s && (
          <Filters schema={s} values={url.filters} onChange={setFilter} />
        )}
        {s && s.search_columns.length > 0 && (
          <label className="ml-auto text-sm">
            <span className="mb-1 block font-medium">Search</span>
            <span className="relative block">
              <Search className="pointer-events-none absolute top-2.5 left-2.5 size-4 text-muted" aria-hidden />
              <Input type="search" aria-label="Search" className="w-64 pl-8" value={searchText}
                placeholder={s.search_columns.join(', ')} onChange={(e) => setSearchText(e.target.value)} />
            </span>
          </label>
        )}
      </div>

      {summary.data && s && (
        <SummaryStrip summary={summary.data} active={summary.data.filter_column
          ? url.filters[summary.data.filter_column] : undefined}
          onPick={(value) => summary.data?.filter_column && setFilter(summary.data.filter_column, value)} />
      )}

      {report && <OperationReport report={report} onClose={() => setReport(null)} />}

      <section className="rounded-lg border border-rule bg-surface" aria-label={s?.label ?? 'Rows'}>
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-rule px-4 py-3">
          <div>
            <h1 className="font-semibold">{s?.label ?? info.label}</h1>
            <p className="font-mono text-xs text-muted">
              {s?.table}{s && s.kind !== 'table' ? ` · read-only ${s.kind}` : ''}
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {canWrite && (<>
              <Button onClick={() => openDialog({ kind: 'form', row: null })} disabled={!s}>
                <Plus className="size-4" aria-hidden /> Add new
              </Button>
              <Button variant="secondary" disabled={ticked.length !== 1}
                onClick={() => openDialog({ kind: 'form', row: ticked[0] })}>
                <Pencil className="size-4" aria-hidden /> Edit selected
              </Button>
              <Button variant="secondary" disabled={ticked.length < 2 || bulkColumns.length === 0}
                onClick={() => openDialog({ kind: 'bulk' })}>
                <PencilRuler className="size-4" aria-hidden /> Bulk edit ({ticked.length})
              </Button>
              <Button variant="danger" disabled={ticked.length === 0} onClick={() => openDialog({ kind: 'delete' })}>
                <Trash2 className="size-4" aria-hidden /> Delete selected ({ticked.length})
              </Button>
            </>)}
            {info.can_promote && (
              <Button variant="secondary" onClick={() => openDialog({ kind: 'promote' })}>
                <ArrowUpRight className="size-4" aria-hidden /> Promote
              </Button>
            )}
            {columns.length > 0 && <ColumnPicker columns={columns} hidden={hiddenColumns} onChange={setHiddenColumns} />}
            <Button variant="secondary" onClick={exportCsv} disabled={!page?.rows.length}>
              <Download className="size-4" aria-hidden /> CSV
            </Button>
          </div>
        </div>

        <div className="space-y-2 px-4 pt-3 empty:hidden">
          <ErrorBanner error={schema.error} onRetry={schema.reload} />
          <ErrorBanner error={rows.error} onRetry={rows.reload} />
        </div>

        {!page || !s ? (
          (rows.loading || schema.loading) && <Spinner label="Loading rows" />
        ) : page.rows.length === 0 ? (
          <div className="p-4"><Empty title="No rows match">Change the filters or the search text.</Empty></div>
        ) : (
          <DataTable rows={page.rows} columns={visibleColumns} selectable={canWrite} selected={new Set(ids)}
            onToggle={toggleRow} onToggleAll={toggleAll} sort={page.sort} direction={page.direction}
            onSort={sortBy} highlight={highlight} loading={rows.loading} />
        )}
        {page && s && (
          <Pagination page={page.page} pageSize={page.page_size} total={page.total} sizes={s.page_sizes}
            onPage={(p) => setUrl({ page: p })} onPageSize={(size) => setUrl({ pageSize: size })} />
        )}
        {page && (
          <details className="border-t border-rule px-4 py-2 text-xs">
            <summary className="cursor-pointer text-muted">SELECT behind this table</summary>
            <pre className="sql mt-2 overflow-x-auto rounded bg-paper p-2 whitespace-pre-wrap">{page.sql}</pre>
          </details>
        )}
      </section>

      {s?.sql_file && (
        <SqlFilePanel entity={name} version={version} busy={loadFile.busy} error={loadFile.error}
          onLoad={() => loadFile.run()} onDismissError={() => loadFile.setError(null)} />
      )}
      {s && dialog?.kind === 'form' && (
        <RecordForm key={dialog.row?._id ?? 'new'} schema={s} row={dialog.row} defaults={url.filters} busy={write.busy} error={write.error}
          onClose={closeDialog} onDismissError={() => write.setError(null)} onSubmit={submitForm(dialog.row)} />
      )}
      {s && dialog?.kind === 'delete' && (
        <DeleteDialog label={s.label} rows={ticked} columns={columns} deletesWith={s.deletes_with}
          busy={write.busy} error={write.error}
          onClose={closeDialog} onDismissError={() => write.setError(null)}
          onConfirm={() => write.run(() => del<Report>(`/entities/${name}/rows`, { ids }))} />
      )}
      {s && dialog?.kind === 'bulk' && (
        <BulkEditDialog columns={bulkColumns} count={ticked.length} busy={write.busy} error={write.error}
          onClose={closeDialog} onDismissError={() => write.setError(null)}
          onConfirm={(column, value) => write.run(() => post<Report>(`/entities/${name}/bulk-update`,
            { ids, column, value }))} />
      )}
      {dialog?.kind === 'promote' && (
        <PromoteDialog ids={ids} busy={write.busy} error={write.error}
          currentYear={summary.data?.filter_column ? url.filters[summary.data.filter_column] ?? '' : ''}
          onClose={closeDialog} onDismissError={() => write.setError(null)}
          onConfirm={(body: PromoteRequest) => write.run(() => post<Report>('/students/promote', body))} />
      )}
    </>
  )
}

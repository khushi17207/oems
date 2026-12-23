import { useCallback, useMemo } from 'react'
import { useSearchParams } from 'react-router-dom'

const FILTER_PREFIX = 'f.'

export interface DashboardUrl {
  entity: string | null
  filters: Record<string, string>
  search: string
  sort: string | null
  direction: 'asc' | 'desc' | null   // null: the entity's default order
  page: number
  pageSize: number | null
}

/** Any change except paging returns to page 1. */
export type SetDashboardUrl = (patch: Partial<DashboardUrl>) => void

/** Dashboard state lives in the query string, so a view can be bookmarked or reloaded. */
export function useDashboardUrl() {
  const [params, setParams] = useSearchParams()

  const state = useMemo<DashboardUrl>(() => {
    const filters: Record<string, string> = {}
    params.forEach((value, key) => {
      if (key.startsWith(FILTER_PREFIX) && value !== '') filters[key.slice(FILTER_PREFIX.length)] = value
    })
    const page = Number(params.get('page'))
    const size = Number(params.get('size'))
    return {
      entity: params.get('entity'),
      filters,
      search: params.get('q') ?? '',
      sort: params.get('sort'),
      direction: params.get('dir') === 'desc' ? 'desc' : params.get('dir') === 'asc' ? 'asc' : null,
      page: Number.isInteger(page) && page > 0 ? page : 1,
      pageSize: Number.isInteger(size) && size > 0 ? size : null,
    }
  }, [params])

  const update = useCallback<SetDashboardUrl>((patch) => {
    setParams((current) => {
      const next = new URLSearchParams(current)
      const set = (key: string, value: string | number | null | undefined) => {
        if (value === null || value === undefined || value === '') next.delete(key)
        else next.set(key, String(value))
      }
      if (patch.entity !== undefined) {
        // A new entity starts from a clean slate.
        for (const key of [...next.keys()]) if (key !== 'size') next.delete(key)
        set('entity', patch.entity)
      }
      if (patch.filters) {
        for (const key of [...next.keys()]) if (key.startsWith(FILTER_PREFIX)) next.delete(key)
        for (const [column, value] of Object.entries(patch.filters)) set(FILTER_PREFIX + column, value)
      }
      if (patch.search !== undefined) set('q', patch.search)
      if (patch.sort !== undefined) set('sort', patch.sort)
      if (patch.direction !== undefined) set('dir', patch.direction)
      if (patch.pageSize !== undefined) set('size', patch.pageSize)
      if (patch.page !== undefined) set('page', patch.page > 1 ? patch.page : null)
      else next.delete('page')
      return next
    }, { replace: true })
  }, [setParams])

  return [state, update] as const
}

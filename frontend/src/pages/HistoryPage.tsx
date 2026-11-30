import { Fragment, useCallback, useEffect, useState } from 'react'
import { useNavigate } from 'react-router'
import emptyHistory from '../assets/illustrations/empty-history.svg'
import emptySearch from '../assets/illustrations/empty-search.svg'
import errorConnection from '../assets/illustrations/error-connection.svg'
import { errorMessage } from '../api/client'
import { clearHistory as clearAllHistory, listHistory } from '../api/endpoints'
import { historyEntryIn } from '../api/mappers'
import type { HistoryQuery, StatusClass } from '../api/types'
import { Icon } from '../components/Icon'
import { Button } from '../components/ui/Button'
import { EmptyState } from '../components/ui/EmptyState'
import { MethodBadge } from '../components/ui/MethodBadge'
import { Pill, StatusPill } from '../components/ui/Pill'
import { Skeleton } from '../components/ui/Skeleton'
import { Select } from '../components/ui/Select'
import { useToast } from '../hooks/useToast'
import { formatClock, formatDay, formatDuration } from '../lib/format'
import { HTTP_METHODS, type HttpMethod } from '../lib/http'
import type { HistoryEntry } from '../types/api'
import type { WorkspaceLocationState } from './WorkspacePage'

type StatusFilter = 'all' | StatusClass
type RangeFilter = '3d' | '7d' | '30d'
const RANGE_DAYS: Record<RangeFilter, number> = { '3d': 3, '7d': 7, '30d': 30 }
const DAY_MS = 24 * 60 * 60 * 1000
export const HISTORY_PAGE_SIZE = 200
export const SEARCH_DEBOUNCE_MS = 250

const NO_FILTERS = { query: '', method: 'all', status: 'all' as StatusFilter, range: '3d' as RangeFilter }

function toQuery(filters: typeof NO_FILTERS): HistoryQuery {
  return {
    q: filters.query.trim() || undefined,
    method: filters.method === 'all' ? undefined : (filters.method as HttpMethod),
    status_class: filters.status === 'all' ? undefined : filters.status,
    from: new Date(Date.now() - RANGE_DAYS[filters.range] * DAY_MS).toISOString(),
    limit: HISTORY_PAGE_SIZE,
  }
}

type Load = { phase: 'loading' } | { phase: 'error'; message: string } | { phase: 'done'; rows: HistoryEntry[]; total: number }

function downloadJson(rows: HistoryEntry[]) {
  const blob = new Blob([JSON.stringify(rows, null, 2)], { type: 'application/json' })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = 'testpilot-history.json'
  link.click()
  URL.revokeObjectURL(url)
}

export function HistoryPage() {
  const navigate = useNavigate()
  const toast = useToast()
  const [filters, setFilters] = useState(NO_FILTERS)
  const [load, setLoad] = useState<Load>({ phase: 'loading' })
  const [reloads, setReloads] = useState(0)

  const reload = useCallback(() => setReloads((n) => n + 1), [])

  useEffect(() => {
    const controller = new AbortController()
    const delay = filters.query ? SEARCH_DEBOUNCE_MS : 0
    const timer = window.setTimeout(() => {
      listHistory(toQuery(filters), controller.signal)
        .then((page) => setLoad({ phase: 'done', rows: page.items.map(historyEntryIn), total: page.total }))
        .catch((e: unknown) => {
          if (!controller.signal.aborted) setLoad({ phase: 'error', message: errorMessage(e) })
        })
    }, delay)
    return () => { window.clearTimeout(timer); controller.abort() }
  }, [filters, reloads])

  const shown = load.phase === 'done' ? load.rows : []
  const total = load.phase === 'done' ? load.total : 0
  const filtered = JSON.stringify(filters) !== JSON.stringify(NO_FILTERS)

  const set = (patch: Partial<typeof NO_FILTERS>) => setFilters((f) => ({ ...f, ...patch }))
  const open = (r: HistoryEntry) => navigate('/workspace', { state: { historyId: r.id } satisfies WorkspaceLocationState })

  async function clearHistory() {
    if (!window.confirm("Delete ALL requests from history (with their tests, results and AI analyses)? This can't be undone.")) return
    try {
      const { deleted } = await clearAllHistory()
      toast(`History cleared · ${deleted} request${deleted === 1 ? '' : 's'} deleted`)
      reload()
    } catch (e) {
      toast(errorMessage(e), 'fail')
    }
  }

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>Request history</h1>
          <p>
            {load.phase === 'done'
              ? `${total} request${total === 1 ? '' : 's'}${total > shown.length ? ` · showing the newest ${shown.length}` : ''} · stored locally · secrets removed before saving`
              : 'Stored locally · secrets removed before saving'}
          </p>
        </div>
        <div className="actions">
          <Button disabled={shown.length === 0} onClick={() => { downloadJson(shown); toast(`Exported ${shown.length} requests`) }}>Export</Button>
          <Button variant="ghost" icon="trash" disabled={load.phase !== 'done' || (total === 0 && !filtered)} onClick={clearHistory}>Clear</Button>
        </div>
      </div>

      <div className="filters">
        <div className="search">
          <Icon name="search" />
          <label className="sr-only" htmlFor="historySearch">Search history</label>
          <input className="input" id="historySearch" placeholder="Search by method or URL…" value={filters.query}
            onChange={(e) => set({ query: e.target.value })} />
        </div>
        <Select aria-label="Method" value={filters.method} onChange={(e) => set({ method: e.target.value })}
          options={[{ value: 'all', label: 'All methods' }, ...HTTP_METHODS.map((m) => ({ value: m, label: m }))]} />
        <Select aria-label="Status" value={filters.status} onChange={(e) => set({ status: e.target.value as StatusFilter })}
          options={[{ value: 'all', label: 'All statuses' }, { value: '2xx', label: '2xx Success' }, { value: '3xx', label: '3xx Redirect' },
            { value: '4xx', label: '4xx Client error' }, { value: '5xx', label: '5xx Server error' }, { value: 'error', label: 'No response' }]} />
        <Select aria-label="Date range" value={filters.range} onChange={(e) => set({ range: e.target.value as RangeFilter })}
          options={[{ value: '3d', label: 'Last 3 days' }, { value: '7d', label: 'Last 7 days' }, { value: '30d', label: 'Last 30 days' }]} />
      </div>

      <div className="card">
        {load.phase === 'loading' ? (
          <div className="pane-body"><Skeleton label="Loading history…" /></div>
        ) : load.phase === 'error' ? (
          <EmptyState illustration={errorConnection} title="Could not load history" action={<Button onClick={reload}>Try again</Button>}>
            {load.message}
          </EmptyState>
        ) : shown.length === 0 && !filtered ? (
          <EmptyState illustration={emptyHistory} title="No requests yet">Requests you send from the workspace appear here.</EmptyState>
        ) : shown.length === 0 ? (
          <EmptyState illustration={emptySearch} title="No requests match"
            action={<Button onClick={() => setFilters(NO_FILTERS)}>Clear filters</Button>}>
            Try a different search or clear the filters.
          </EmptyState>
        ) : (
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr><th>Time</th><th>Method</th><th>URL</th><th>Status</th><th style={{ textAlign: 'right' }}>Duration</th></tr>
              </thead>
              <tbody>
                {shown.map((r, i) => {
                  const day = formatDay(r.at)
                  const newDay = i === 0 || formatDay(shown[i - 1].at) !== day
                  return (
                    <Fragment key={r.id}>
                      {newDay && <tr className="day-row"><td colSpan={5}>{day}</td></tr>}
                      <tr tabIndex={0} aria-label={`Open ${r.method} ${r.url} in the workspace`} onClick={() => open(r)}
                        onKeyDown={(e) => { if (e.key === 'Enter') open(r) }}>
                        <td className="time">{formatClock(r.at)}</td>
                        <td><MethodBadge method={r.method} /></td>
                        <td className="url" title={r.url}>{r.url}</td>
                        <td>{r.status !== null ? <StatusPill status={r.status} /> : <Pill tone="fail">{r.errorCode ?? 'No response'}</Pill>}</td>
                        <td className="num">{r.timeMs !== null ? formatDuration(r.timeMs) : '—'}</td>
                      </tr>
                    </Fragment>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  )
}

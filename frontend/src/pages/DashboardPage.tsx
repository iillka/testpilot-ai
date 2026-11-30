import { useCallback, useEffect, useState } from 'react'
import errorConnection from '../assets/illustrations/error-connection.svg'
import { errorMessage } from '../api/client'
import { getDashboard } from '../api/endpoints'
import type { DashboardOut, DashboardRange, KpiOut } from '../api/types'
import { ActivityChart } from '../components/ActivityChart'
import { Icon, type IconName } from '../components/Icon'
import { RichText } from '../components/RichText'
import { Sparkline } from '../components/Sparkline'
import { Button, ButtonLink } from '../components/ui/Button'
import { Card } from '../components/ui/Card'
import { EmptyState } from '../components/ui/EmptyState'
import { MethodBadge } from '../components/ui/MethodBadge'
import { SegmentedControl } from '../components/ui/SegmentedControl'
import { Skeleton } from '../components/ui/Skeleton'
import { formatNumber, timeAgo } from '../lib/format'

type Range = DashboardRange
const RANGE_LABEL: Record<Range, string> = { '24h': 'Last 24 hours', '7d': 'Last 7 days', '30d': 'Last 30 days' }
const utcOffsetMinutes = () => -new Date().getTimezoneOffset()
const ms = (value: number | null) => (value === null ? '—' : value)

type Load = { phase: 'loading' } | { phase: 'error'; message: string } | { phase: 'done'; data: DashboardOut }
const FEED_ICON: Record<'run' | 'ai' | 'req', IconName> = { run: 'results', ai: 'ai-pulse', req: 'send' }

interface KpiCardProps {
  label: string
  icon: IconName
  kpi: KpiOut
  range: Range
  spark: number[]
  color: string
  goodWhenDown?: boolean
}

function KpiCard({ label, icon, kpi, range, spark, color, goodWhenDown = false }: KpiCardProps) {
  const rising = (kpi.delta ?? 0) >= 0
  const deltaClass = rising ? (goodWhenDown ? 'down' : 'up') : (goodWhenDown ? 'good-down' : 'down')
  return (
    <div className="card kpi">
      <div className="kpi-top"><Icon name={icon} className="icon icon-sm" /><span>{label}</span></div>
      <div className="kpi-value">{formatNumber(kpi.value)}</div>
      <div className="kpi-foot">
        {kpi.delta === null ? (
          <span className="delta muted">no earlier data</span>
        ) : (
          <span className={`delta ${deltaClass}`}>
            {rising ? '▲' : '▼'} {Math.abs(kpi.delta)}% <span className="faint">vs previous {range}</span>
          </span>
        )}
        <Sparkline values={spark} color={color} />
      </div>
    </div>
  )
}

export function DashboardPage() {
  const [range, setRange] = useState<Range>('7d')
  const [load, setLoad] = useState<Load>({ phase: 'loading' })
  const [reloads, setReloads] = useState(0)
  const reload = useCallback(() => setReloads((n) => n + 1), [])

  useEffect(() => {
    const controller = new AbortController()
    setLoad({ phase: 'loading' })
    getDashboard(range, utcOffsetMinutes(), controller.signal)
      .then((data) => setLoad({ phase: 'done', data }))
      .catch((e: unknown) => { if (!controller.signal.aborted) setLoad({ phase: 'error', message: errorMessage(e) }) })
    return () => controller.abort()
  }, [range, reloads])

  const head = (
    <div className="page-head">
      <div>
        <h1>Dashboard</h1>
        <p>{RANGE_LABEL[range]} · this computer</p>
      </div>
      <div className="actions">
        <SegmentedControl<Range> label="Range" value={range} onChange={setRange}
          options={[{ value: '24h', label: '24h' }, { value: '7d', label: '7d' }, { value: '30d', label: '30d' }]} />
        <ButtonLink to="/workspace" variant="primary" icon="plus">New request</ButtonLink>
      </div>
    </div>
  )

  if (load.phase !== 'done') {
    return (
      <div className="page">
        {head}
        {load.phase === 'loading' ? (
          <div className="card"><div className="card-body"><Skeleton label="Loading statistics…" /></div></div>
        ) : (
          <EmptyState variant="card" illustration={errorConnection} title="Could not load statistics" action={<Button onClick={reload}>Try again</Button>}>
            {load.message}
          </EmptyState>
        )}
      </div>
    )
  }

  const d = load.data
  const totals = d.series.passed.map((p, i) => p + d.series.failed[i])
  const mixTotal = d.status_mix.reduce((sum, s) => sum + s.value, 0)
  const maxP95 = Math.max(1, ...d.slowest.map((e) => e.p95))
  const now = Date.now()

  return (
    <div className="page">
      {head}

      <div className="kpis">
        <KpiCard label="API requests" icon="send" kpi={d.kpis.requests} range={range} spark={d.series.requests} color="var(--ink-2)" />
        <KpiCard label="Tests executed" icon="play" kpi={d.kpis.tests} range={range} spark={totals} color="var(--ink-2)" />
        <KpiCard label="Passed" icon="check-circle" kpi={d.kpis.passed} range={range} spark={d.series.passed} color="var(--pass)" />
        <KpiCard label="Failed" icon="x-circle" kpi={d.kpis.failed} range={range} spark={d.series.failed} color="var(--fail)" goodWhenDown />
      </div>

      <div className="dash-grid">
        <section className="card" aria-label="Test activity">
          <div className="card-head">
            <h2>Test activity</h2>
            <span className="sub">
              passed / failed per {range === '24h' ? 'hour' : 'day'} · p95 latency
              {d.success_rate !== null && ` · ${Math.round(d.success_rate * 100)}% passed`}
            </span>
            <div className="chart-legend hide-sm" aria-hidden="true">
              <span><i style={{ background: 'var(--pass)' }} />Passed</span>
              <span><i style={{ background: 'var(--fail)' }} />Failed</span>
              <span><i style={{ background: 'var(--info)', height: 2 }} />p95</span>
            </div>
          </div>
          <div className="card-body" style={{ padding: '12px 8px 4px' }}>
            <ActivityChart days={d.series.labels} passed={d.series.passed} failed={d.series.failed} latencyP95={d.series.p95}
              unit={range === '24h' ? 'hour' : 'day'} />
          </div>
        </section>

        <Card title="Response time" subtitle="all requests" padded={false}>
          <div className="lat-stats">
            <div><span className="label">p50</span><b>{ms(d.latency.p50)}<small>ms</small></b></div>
            <div><span className="label">avg</span><b>{ms(d.latency.avg)}<small>ms</small></b></div>
            <div><span className="label">p95</span><b>{ms(d.latency.p95)}<small>ms</small></b></div>
            <div><span className="label">p99</span><b style={{ color: 'var(--warn)' }}>{ms(d.latency.p99)}<small>ms</small></b></div>
          </div>
          <div className="card-body">
            <span className="label">Status codes</span>
            {mixTotal === 0 && <p className="muted" style={{ fontSize: 12, marginTop: 6 }}>No requests in this period.</p>}
            <div className="mix" aria-hidden="true">
              {d.status_mix.map((s) => <i key={s.label} style={{ flex: s.value, background: `var(--${s.tone})` }} />)}
            </div>
            {d.status_mix.map((s) => (
              <div key={s.label} className="mix-row">
                <i style={{ background: `var(--${s.tone})` }} />{s.label}
                <b>{formatNumber(s.value)} <span className="faint">{((s.value / mixTotal) * 100).toFixed(1)}%</span></b>
              </div>
            ))}
          </div>
        </Card>
      </div>

      <div className="dash-bottom">
        <Card title="Slowest endpoints" subtitle="p95" padded={false}
          actions={<ButtonLink to="/history" variant="ghost" size="sm">View all</ButtonLink>}>
          {d.slowest.length === 0 && <div className="card-body muted">No answered requests in this period.</div>}
          {d.slowest.map((e) => (
            <div key={`${e.method} ${e.path}`} className="endpoint-row">
              <MethodBadge method={e.method} />
              <span className="path">{e.path}</span>
              <span className="meter" aria-hidden="true"><i className={e.p95 > 500 ? 'hot' : undefined} style={{ width: `${(e.p95 / maxP95) * 100}%` }} /></span>
              <span className="mono" style={{ textAlign: 'right' }} title={`${e.count} request${e.count === 1 ? '' : 's'}`}>{e.p95}ms</span>
            </div>
          ))}
        </Card>

        <Card title="Recent activity" padded={false}
          actions={<ButtonLink to="/history" variant="ghost" size="sm">History</ButtonLink>}>
          {d.activity.length === 0 && <div className="card-body muted">Nothing yet. Send a request from the workspace.</div>}
          {d.activity.map((a, i) => (
            <div key={`${a.at}-${i}`} className="feed-item">
              <span className={`feed-ico ${a.tone}`}><Icon name={FEED_ICON[a.kind]} className="icon icon-sm" /></span>
              <div className="grow">
                <div><RichText text={a.text} /></div>
                <div className="meta">{a.meta} · {timeAgo(a.at, now)}</div>
              </div>
            </div>
          ))}
        </Card>
      </div>
    </div>
  )
}

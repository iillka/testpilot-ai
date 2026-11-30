import { useState } from 'react'

interface ActivityChartProps {
  days: readonly string[]
  passed: readonly number[]
  failed: readonly number[]
  latencyP95: readonly (number | null)[]
  unit?: 'day' | 'hour'
}

const W = 720, H = 240, PAD_L = 36, PAD_R = 40, PAD_T = 12, PAD_B = 26
const INNER_W = W - PAD_L - PAD_R
const INNER_H = H - PAD_T - PAD_B

const niceMax = (v: number, step: number) => Math.max(step, Math.ceil(v / step) * step)

export function niceStep(peak: number): number {
  const raw = Math.max(1, peak / 4)
  const power = 10 ** Math.floor(Math.log10(raw))
  for (const m of [1, 2, 5, 10]) if (m * power >= raw) return m * power
  return 10 * power
}

export function lineSegments(values: readonly (number | null)[]): { start: number; values: number[] }[] {
  const segments: { start: number; values: number[] }[] = []
  values.forEach((v, i) => {
    if (v === null) return
    const last = segments.at(-1)
    if (last && last.start + last.values.length === i) last.values.push(v)
    else segments.push({ start: i, values: [v] })
  })
  return segments
}

export function ActivityChart({ days, passed, failed, latencyP95, unit = 'day' }: ActivityChartProps) {
  const [hover, setHover] = useState<number | null>(null)
  const n = days.length
  const barW = INNER_W / n
  const step = niceStep(Math.max(...passed.map((p, i) => p + failed[i])))
  const max = niceMax(Math.max(...passed.map((p, i) => p + failed[i])), step)
  const latMax = niceMax(Math.max(0, ...latencyP95.filter((v): v is number => v !== null)), 250)
  const y = (v: number) => PAD_T + INNER_H - (v / max) * INNER_H
  const ly = (v: number) => PAD_T + INNER_H - (v / latMax) * INNER_H
  const ticks = Array.from({ length: max / step + 1 }, (_, i) => i * step)
  const latTicks = [0, latMax / 2, latMax]
  const cx = (i: number) => PAD_L + i * barW + barW / 2
  const lines = lineSegments(latencyP95).map(({ start, values }) => (values.length === 1
    ? `${cx(start) - 4},${ly(values[0])} ${cx(start) + 4},${ly(values[0])}`
    : values.map((v, k) => `${cx(start + k)},${ly(v)}`).join(' ')))

  return (
    <div style={{ position: 'relative' }}>
      <svg className="chart" viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" role="img"
        aria-label={`Tests passed and failed per ${unit} from ${days[0]} to ${days[n - 1]}, with p95 latency`}>
        {ticks.map((t) => (
          <g key={t}>
            <line className="grid" x1={PAD_L} x2={W - PAD_R} y1={y(t)} y2={y(t)} />
            <text x={PAD_L - 8} y={y(t) + 3} textAnchor="end">{t}</text>
          </g>
        ))}
        {latTicks.map((t) => <text key={t} x={W - PAD_R + 8} y={ly(t) + 3}>{t}ms</text>)}
        <g className="bars">
          {days.map((day, i) => {
            const p = passed[i], f = failed[i]
            const x = PAD_L + i * barW + barW * 0.22, w = barW * 0.56
            return (
              <g key={day} data-i={i} onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)}>
                <rect x={PAD_L + i * barW} y={PAD_T} width={barW} height={INNER_H} fill="transparent" />
                <rect className="bar-pass" x={x} y={y(p + f)} width={w} height={y(f) - y(p + f)} rx="2" />
                <rect className="bar-fail" x={x} y={y(f)} width={w} height={PAD_T + INNER_H - y(f)} rx="2" />
                {i % 2 === 1 && <text x={PAD_L + i * barW + barW / 2} y={H - 8} textAnchor="middle">{day.split(' ')[1]}</text>}
              </g>
            )
          })}
        </g>
        {lines.map((points) => <polyline key={points} className="line" points={points} vectorEffect="non-scaling-stroke" />)}
      </svg>
      <table className="sr-only">
        <caption>Tests and p95 latency per {unit}</caption>
        <thead><tr><th scope="col">{unit === 'hour' ? 'Hour' : 'Day'}</th><th scope="col">Passed</th><th scope="col">Failed</th><th scope="col">p95</th></tr></thead>
        <tbody>
          {days.map((day, i) => (
            <tr key={day}><th scope="row">{day}</th><td>{passed[i]}</td><td>{failed[i]}</td><td>{latencyP95[i] === null ? 'no requests' : `${latencyP95[i]} ms`}</td></tr>
          ))}
        </tbody>
      </table>
      <div
        className="chart-tip"
        role="presentation"
        style={hover === null ? { opacity: 0 } : {
          opacity: 1,
          top: 8,
          left: `min(calc(${((PAD_L + hover * barW + barW / 2) / W) * 100}% + 10px), calc(100% - 140px))`,
        }}
      >
        {hover !== null && (
          <>
            <b>{days[hover]}</b><br />
            <span style={{ color: 'var(--pass)' }}>● {passed[hover]} passed</span><br />
            <span style={{ color: 'var(--fail)' }}>● {failed[hover]} failed</span><br />
            <span style={{ color: 'var(--info)' }}>— p95 {latencyP95[hover] === null ? 'no requests' : `${latencyP95[hover]} ms`}</span>
          </>
        )}
      </div>
    </div>
  )
}

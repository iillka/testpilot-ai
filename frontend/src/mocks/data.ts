import type { DashboardStats } from '../types/api'

export const MOCK_BASE_URL = 'https://api.acme.dev'

export const mockDashboard: DashboardStats = {
  kpis: {
    requests: { value: 12482, delta: 8.4 },
    tests: { value: 3916, delta: 14.2 },
    passed: { value: 3651, delta: 11.9 },
    failed: { value: 265, delta: -6.1 },
  },
  latency: { p50: 142, avg: 186, p95: 388, p99: 912 },
  days: ['Nov 16', 'Nov 17', 'Nov 18', 'Nov 19', 'Nov 20', 'Nov 21', 'Nov 22', 'Nov 23', 'Nov 24', 'Nov 25', 'Nov 26', 'Nov 27', 'Nov 28', 'Nov 29'],
  passedSeries: [212, 248, 236, 290, 312, 180, 164, 276, 301, 322, 298, 344, 361, 355],
  failedSeries: [31, 28, 40, 22, 19, 12, 10, 35, 26, 18, 21, 16, 24, 19],
  latencyP95: [402, 395, 428, 377, 361, 340, 352, 415, 398, 372, 366, 381, 394, 388],
  slowest: [
    { method: 'POST', path: '/v1/orders', p95: 742 },
    { method: 'GET', path: '/v1/orders', p95: 512 },
    { method: 'POST', path: '/v1/auth/token', p95: 388 },
    { method: 'GET', path: '/v1/users/:id', p95: 184 },
    { method: 'PATCH', path: '/v1/users/:id', p95: 162 },
  ],
  statusMix: [
    { label: '2xx', value: 11204, tone: 'pass' },
    { label: '4xx', value: 1031, tone: 'warn' },
    { label: '5xx', value: 247, tone: 'fail' },
  ],
  activity: [
    { kind: 'run', text: 'Suite **Users · CRUD** finished', meta: '22 passed · 2 failed', tone: 'fail', at: '2026-11-29T10:42:00Z' },
    { kind: 'ai', text: 'AI generated **8 tests** for `GET /v1/users/:id`', meta: 'awaiting review', tone: 'ai', at: '2026-11-29T10:38:00Z' },
    { kind: 'req', text: '`POST /v1/orders` returned **201**', meta: '742 ms', tone: 'pass', at: '2026-11-29T10:31:00Z' },
    { kind: 'run', text: 'Suite **Auth · tokens** finished', meta: '12 passed', tone: 'pass', at: '2026-11-29T09:58:00Z' },
    { kind: 'req', text: '`DELETE /v1/sessions/current` returned **500**', meta: '1.2 s', tone: 'fail', at: '2026-11-29T09:41:00Z' },
    { kind: 'ai', text: 'AI explained a failure in **Orders · status**', meta: '1 fix suggested', tone: 'ai', at: '2026-11-29T09:20:00Z' },
  ],
}

export const MOCK_NOW = '2026-11-29T10:45:00Z'

import type { HttpMethod } from '../lib/http'

export interface KeyValue {
  id: string
  enabled: boolean
  key: string
  value: string
  description?: string
}

export type AuthType = 'bearer' | 'api_key' | 'basic' | 'oauth2' | 'none'

export interface RequestDraft {
  method: HttpMethod
  url: string
  params: KeyValue[]
  headers: KeyValue[]
  body: string
  authType: AuthType
}

export interface ApiResponse {
  status: number
  timeMs: number
  sizeBytes: number
  headers: [string, string][]
  body?: unknown
  bodyText?: string
}

export type TestStatus = 'pass' | 'fail' | 'pending' | 'running'

export type Approval = 'pending' | 'approved' | 'rejected'

export interface FailureAnalysis {
  summary: string
  causes: string[]
  suggestions: string[]
  confidence: number | null
  isMock: boolean
  provider: string
}

export interface RequestReview {
  method: HttpMethod
  fullUrl: string
  headers: [string, string][]
  body: string | null
  writesData: boolean
  auth: string
}

export interface TestCase {
  id: number
  requestId: number
  name: string
  category: string
  status: TestStatus
  approval: Approval
  timeMs: number | null
  expected: string
  actual: string
  assertion: string
  rulesJson: string
  source: 'ai' | 'manual'
  isMock: boolean
  review: RequestReview | null
  resultId: number | null
  analysis?: FailureAnalysis
}

export interface HistoryEntry {
  id: number
  at: string
  method: HttpMethod
  url: string
  status: number | null
  timeMs: number | null
  errorCode: string | null
}

export interface Kpi {
  value: number
  delta: number
}

export interface DashboardStats {
  kpis: { requests: Kpi; tests: Kpi; passed: Kpi; failed: Kpi }
  latency: { p50: number; avg: number; p95: number; p99: number }
  days: string[]
  passedSeries: number[]
  failedSeries: number[]
  latencyP95: number[]
  slowest: { method: HttpMethod; path: string; p95: number }[]
  statusMix: { label: string; value: number; tone: 'pass' | 'warn' | 'fail' }[]
  activity: { kind: 'run' | 'ai' | 'req'; text: string; meta: string; tone: 'pass' | 'fail' | 'ai'; at: string }[]
}

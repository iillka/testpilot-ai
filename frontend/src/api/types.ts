import type { HttpMethod } from '../lib/http'

export interface ErrorBody {
  code: string
  message: string
}


export interface KeyValueIn {
  enabled: boolean
  key: string
  value: string
}

export type AuthIn =
  | { type: 'none' }
  | { type: 'bearer'; token: string; prefix: string }
  | { type: 'api_key'; header_name: string; value: string }
  | { type: 'basic'; username: string; password: string }

export interface ExecuteRequestIn {
  method: HttpMethod
  url: string
  query_params: KeyValueIn[]
  headers: KeyValueIn[]
  body: string | null
  auth: AuthIn
  confirm_write: boolean
}

export interface ResponseDataOut {
  status: number
  headers: [string, string][]
  body_kind: 'json' | 'text' | 'binary' | 'empty'
  body_json: unknown
  body_text: string | null
  size_bytes: number
}

export interface ExecuteResponseOut {
  response: ResponseDataOut | null
  error: ErrorBody | null
  time_ms: number
  redirects: number
  final_url: string
  history_id: number | null
}


export type StatusClass = '2xx' | '3xx' | '4xx' | '5xx' | 'error'

export interface HistoryItemOut {
  id: number
  method: HttpMethod
  url: string
  status_code: number | null
  time_ms: number | null
  size_bytes: number | null
  error_code: string | null
  created_at: string
}

export interface HistoryPageOut {
  items: HistoryItemOut[]
  total: number
  limit: number
  offset: number
}

export interface HistoryDetailOut {
  id: number
  request: {
    method: HttpMethod
    url: string
    query_params: [string, string][]
    headers: [string, string][]
    body: string | null
    auth_type: string
    created_at: string
  }
  response: {
    status_code: number | null
    headers: [string, string][]
    body_kind: string
    body: string | null
    size_bytes: number
    time_ms: number
    redirects: number
    final_url: string | null
    error_code: string | null
    error_message: string | null
  } | null
}

export interface HistoryQuery {
  q?: string
  method?: HttpMethod
  status_class?: StatusClass
  from?: string
  to?: string
  limit?: number
  offset?: number
}


export type AssertionRule = Record<string, unknown> & { type: string }

export interface TestRequestOut {
  method: HttpMethod
  url: string
  query_params: KeyValueIn[]
  headers: KeyValueIn[]
  body: string | null
}

export interface RequestReviewOut {
  method: HttpMethod
  full_url: string
  headers: [string, string][]
  body: string | null
  writes_data: boolean
  auth: string
}

export interface TestCaseOut {
  id: number
  request_id: number
  name: string
  category: 'normal' | 'negative' | 'edge'
  source: 'manual' | 'ai'
  is_mock: boolean
  status: 'pending' | 'approved' | 'rejected'
  execution_mode: 'validates_existing_response' | 'sends_new_request'
  request: TestRequestOut | null
  assertions: AssertionRule[]
  rules: string[]
  review: RequestReviewOut | null
  last_result: TestResultOut | null
  created_at: string
  updated_at: string
}

export interface TestCaseUpdateIn {
  name?: string
  assertions?: AssertionRule[]
}

export interface AssertionResultOut {
  rule: string
  passed: boolean
  actual: string
  message: string
}

export interface TestResultOut {
  id: number
  test_case_id: number
  name: string
  passed: boolean
  time_ms: number | null
  error_message: string | null
  assertions: AssertionResultOut[]
}

export interface RunOut {
  id: number
  started_at: string
  finished_at: string | null
  total: number
  passed: number
  failed: number
  results: TestResultOut[]
}

export interface RunTestsIn {
  test_ids: number[]
  confirm_writes: boolean
}


export interface GenerateTestsOut {
  analysis_id: number
  provider: string
  model: string
  is_mock: boolean
  created: { test: TestCaseOut; rationale: string; fails_on_saved_response: string[] }[]
  discarded: number
  duplicates: number
  body_included: boolean
  notes: string[]
}

export interface AnalysisOut {
  id: number
  test_result_id: number | null
  kind: string
  provider: string
  model: string
  is_mock: boolean
  summary: string
  causes: string[]
  suggestions: string[]
  confidence: number | null
  created_at: string
  reused: boolean
  notes: string[]
}


export type DashboardRange = '24h' | '7d' | '30d'

export interface KpiOut {
  value: number
  delta: number | null
}

export interface DashboardOut {
  range: DashboardRange
  kpis: { requests: KpiOut; tests: KpiOut; passed: KpiOut; failed: KpiOut }
  success_rate: number | null
  latency: { p50: number | null; avg: number | null; p95: number | null; p99: number | null }
  series: { labels: string[]; requests: number[]; passed: number[]; failed: number[]; p95: (number | null)[] }
  status_mix: { label: string; value: number; tone: 'pass' | 'info' | 'warn' | 'fail' | 'faint' }[]
  slowest: { method: HttpMethod; path: string; p95: number; count: number }[]
  activity: { kind: 'run' | 'ai' | 'req'; text: string; meta: string; tone: 'pass' | 'fail' | 'ai'; at: string }[]
}


export interface UserSettingsOut {
  ai_provider: AIProviderName
  gemini_model: string
  ai_temperature: number
  send_response_bodies: boolean
  request_timeout_ms: number
  follow_redirects: boolean
  default_headers: KeyValueIn[]
}

export interface SettingsOut extends UserSettingsOut {
  gemini_models: string[]
  key_configured: boolean
  verify_ssl: true
  compatible_configured: boolean
  compatible_model: string | null
  compatible_server: string | null
}

export type SettingsUpdateIn = Partial<UserSettingsOut>

export type AIState = 'mock' | 'ready' | 'unknown' | 'not_configured' | 'rate_limited' | 'quota_exhausted' | 'timeout' | 'invalid_output' | 'unavailable'

export type AIProviderName = 'gemini' | 'openai_compatible' | 'mock'

export interface AIStatusOut {
  provider: AIProviderName
  model: string
  is_mock: boolean
  key_configured: boolean
  state: AIState
  message: string
  last_success_at: string | null
  last_checked_at: string | null
}

import type { AuthValues } from '../components/workspace/AuthSettings'
import { newRowId } from '../components/ui/KeyValueEditor'
import { paramsFromUrl } from '../lib/url'
import type { ApiResponse, FailureAnalysis, HistoryEntry, KeyValue, RequestDraft, TestCase, TestStatus } from '../types/api'
import type {
  AnalysisOut,
  AuthIn,
  ExecuteRequestIn,
  ExecuteResponseOut,
  HistoryDetailOut,
  HistoryItemOut,
  KeyValueIn,
  TestCaseOut,
  TestResultOut,
} from './types'

export const REDACTED = '[REDACTED]'


function pairsOut(rows: readonly KeyValue[]): KeyValueIn[] {
  return rows.filter((r) => r.key.trim()).map((r) => ({ enabled: r.enabled, key: r.key.trim(), value: r.value }))
}

export function authOut(type: RequestDraft['authType'], values: AuthValues): AuthIn {
  switch (type) {
    case 'bearer': return { type: 'bearer', token: values.token, prefix: values.prefix }
    case 'api_key': return { type: 'api_key', header_name: values.apiKeyHeader, value: values.apiKeyValue }
    case 'basic': return { type: 'basic', username: values.username, password: values.password }
    default: return { type: 'none' }
  }
}

export function missingAuth(type: RequestDraft['authType'], values: AuthValues): string | null {
  if (type === 'bearer' && !values.token) return 'Enter a token, or choose “No auth”.'
  if (type === 'api_key' && (!values.apiKeyValue || !values.apiKeyHeader.trim())) return 'Enter the API key header name and key, or choose “No auth”.'
  if (type === 'basic' && !values.username) return 'Enter a username, or choose “No auth”.'
  if (type === 'oauth2') return 'OAuth 2.0 is planned after the MVP. Use a bearer token for now.'
  return null
}

export function executeRequestOut(draft: RequestDraft, auth: AuthValues, confirmWrite: boolean): ExecuteRequestIn {
  return {
    method: draft.method,
    url: draft.url.trim(),
    query_params: pairsOut(draft.params),
    headers: pairsOut(draft.headers),
    body: draft.body.trim() ? draft.body : null,
    auth: authOut(draft.authType, auth),
    confirm_write: confirmWrite,
  }
}


function bodyFields(kind: string, json: unknown, text: string | null, sizeBytes: number): Pick<ApiResponse, 'body' | 'bodyText'> {
  if (kind === 'json') return { body: json }
  if (kind === 'binary') return { bodyText: `(binary content, ${sizeBytes} bytes, not shown)` }
  return { bodyText: text ?? '' }
}

export function apiResponseIn(out: ExecuteResponseOut): ApiResponse | null {
  const r = out.response
  if (!r) return null
  return { status: r.status, timeMs: out.time_ms, sizeBytes: r.size_bytes, headers: r.headers, ...bodyFields(r.body_kind, r.body_json, r.body_text, r.size_bytes) }
}

function rowsIn(pairs: [string, string][]): { rows: KeyValue[]; redacted: number } {
  let redacted = 0
  const rows = pairs.map(([key, value]) => {
    if (value === REDACTED) {
      redacted += 1
      return { id: newRowId(), enabled: false, key, value: '' }
    }
    return { id: newRowId(), enabled: true, key, value }
  })
  return { rows, redacted }
}

export function draftFromHistory(detail: HistoryDetailOut): { draft: RequestDraft; redacted: number } {
  const { base, params: urlParams } = paramsFromUrl(detail.request.url, [], newRowId)
  const params = rowsIn(detail.request.query_params)
  const headers = rowsIn(detail.request.headers)
  const fromUrl = urlParams.map((p) => (p.value === REDACTED ? { ...p, enabled: false, value: '' } : p))
  const authType = (['bearer', 'api_key', 'basic', 'none'] as const).find((t) => t === detail.request.auth_type) ?? 'none'
  return {
    draft: { method: detail.request.method, url: base, params: [...fromUrl, ...params.rows], headers: headers.rows, body: detail.request.body ?? '', authType },
    redacted: params.redacted + headers.redacted + urlParams.filter((p) => p.value === REDACTED).length + (authType === 'none' ? 0 : 1),
  }
}

export function responseFromHistory(detail: HistoryDetailOut): ApiResponse | null {
  const r = detail.response
  if (!r || r.status_code === null) return null
  let json: unknown
  let kind = r.body_kind
  if (kind === 'json' && r.body) {
    try { json = JSON.parse(r.body) } catch { kind = 'text' }
  }
  return { status: r.status_code, timeMs: r.time_ms, sizeBytes: r.size_bytes, headers: r.headers, ...bodyFields(kind, json, r.body, r.size_bytes) }
}

export function historyEntryIn(item: HistoryItemOut): HistoryEntry {
  return { id: item.id, at: item.created_at, method: item.method, url: item.url, status: item.status_code, timeMs: item.time_ms, errorCode: item.error_code }
}


export function analysisIn(out: AnalysisOut): FailureAnalysis {
  return { summary: out.summary, causes: out.causes, suggestions: out.suggestions, confidence: out.confidence, isMock: out.is_mock, provider: out.provider }
}

export function testCaseIn(out: TestCaseOut, result?: TestResultOut, analysis?: FailureAnalysis): TestCase {
  const status: TestStatus = result ? (result.passed ? 'pass' : 'fail') : 'pending'
  const failing = result?.assertions.filter((a) => !a.passed) ?? []
  const actual = !result
    ? out.status === 'approved' ? 'Not run yet.' : 'Not run yet: approve the test first.'
    : failing.length ? failing.map((a) => a.message).join('\n') : result.assertions.map((a) => `${a.rule} ✓`).join('\n')
  return {
    id: out.id,
    requestId: out.request_id,
    name: out.name,
    category: out.category,
    status,
    approval: out.status,
    timeMs: result?.time_ms ?? null,
    expected: out.rules.join('\n'),
    actual,
    assertion: out.rules.join('\n'),
    rulesJson: JSON.stringify(out.assertions, null, 2),
    source: out.source,
    isMock: out.is_mock,
    review: out.review && {
      method: out.review.method, fullUrl: out.review.full_url, headers: out.review.headers, body: out.review.body,
      writesData: out.review.writes_data, auth: out.review.auth,
    },
    resultId: result?.id ?? null,
    analysis,
  }
}

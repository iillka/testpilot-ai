import { describe, expect, it } from 'vitest'
import { apiResponseIn, authOut, draftFromHistory, executeRequestOut, missingAuth, REDACTED } from '../api/mappers'
import type { HistoryDetailOut } from '../api/types'
import { EMPTY_AUTH } from '../components/workspace/AuthSettings'

describe('credentials', () => {
  it('refuses incomplete credentials of every kind before anything is sent', () => {
    expect(missingAuth('none', EMPTY_AUTH)).toBeNull()
    expect(missingAuth('bearer', EMPTY_AUTH)).toMatch(/Enter a token/)
    expect(missingAuth('api_key', EMPTY_AUTH)).toMatch(/API key header name and key/)
    expect(missingAuth('api_key', { ...EMPTY_AUTH, apiKeyValue: 'k', apiKeyHeader: '  ' })).toMatch(/header name/)
    expect(missingAuth('api_key', { ...EMPTY_AUTH, apiKeyValue: 'k' })).toBeNull()
    expect(missingAuth('basic', EMPTY_AUTH)).toMatch(/Enter a username/)
    expect(missingAuth('basic', { ...EMPTY_AUTH, username: 'sam' })).toBeNull()
    expect(missingAuth('oauth2', EMPTY_AUTH)).toMatch(/planned after the MVP/)
  })

  it('sends each kind in the backend\'s shape; OAuth 2.0 sends nothing', () => {
    const values = { ...EMPTY_AUTH, token: 't', apiKeyValue: 'k', username: 'u', password: 'p' }
    expect(authOut('api_key', values)).toEqual({ type: 'api_key', header_name: 'X-API-Key', value: 'k' })
    expect(authOut('basic', values)).toEqual({ type: 'basic', username: 'u', password: 'p' })
    expect(authOut('oauth2', values)).toEqual({ type: 'none' })
  })
})

describe('the request that is sent', () => {
  it('drops rows without a name, trims names and sends an empty body as null', () => {
    const out = executeRequestOut({
      method: 'GET', url: ' https://api.example.com/x ', body: '   ', authType: 'none',
      params: [{ id: '1', enabled: true, key: ' q ', value: 'a b' }, { id: '2', enabled: true, key: '', value: 'lost' }],
      headers: [{ id: '3', enabled: false, key: 'X-Off', value: '1' }],
    }, EMPTY_AUTH, false)
    expect(out).toMatchObject({ url: 'https://api.example.com/x', body: null, confirm_write: false })
    expect(out.query_params).toEqual([{ enabled: true, key: 'q', value: 'a b' }])
    expect(out.headers).toEqual([{ enabled: false, key: 'X-Off', value: '1' }])
  })
})

describe('reopening a saved request', () => {
  const detail = (url: string, authType = 'none'): HistoryDetailOut => ({
    id: 1,
    request: { method: 'GET', url, query_params: [], headers: [['X-Key', REDACTED]], body: null, auth_type: authType, created_at: '2026-11-30T09:00:00Z' },
    response: null,
  })

  it('never re-sends "[REDACTED]", also when it is inside the saved URL, and counts what must be re-entered', () => {
    const { draft, redacted } = draftFromHistory(detail(`https://api.example.com/x?api_key=${REDACTED}&page=2`, 'bearer'))
    expect(draft.url).toBe('https://api.example.com/x')
    expect(draft.params.map((p) => [p.key, p.value, p.enabled])).toEqual([['api_key', '', false], ['page', '2', true]])
    expect(draft.headers.map((h) => [h.key, h.value, h.enabled])).toEqual([['X-Key', '', false]])
    expect(draft.authType).toBe('bearer')
    expect(redacted).toBe(3)
  })

  it('treats an unknown auth type as none', () => {
    expect(draftFromHistory(detail('https://api.example.com/x', 'something-new')).draft.authType).toBe('none')
  })
})

describe('showing a response', () => {
  it('never renders binary content, and shows empty and text bodies as text', () => {
    const base = { error: null, time_ms: 5, redirects: 0, final_url: 'https://api.example.com/x', history_id: 1 }
    const response = (kind: 'binary' | 'empty' | 'text', text: string | null) =>
      apiResponseIn({ ...base, response: { status: 200, headers: [], body_kind: kind, body_json: null, body_text: text, size_bytes: 2048 } })
    expect(response('binary', null)?.bodyText).toBe('(binary content, 2048 bytes, not shown)')
    expect(response('empty', null)?.bodyText).toBe('')
    expect(response('text', 'hello')?.bodyText).toBe('hello')
    expect(apiResponseIn({ ...base, response: null })).toBeNull()
  })
})

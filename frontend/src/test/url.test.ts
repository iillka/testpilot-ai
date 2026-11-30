import { describe, expect, it } from 'vitest'
import { buildUrl, hostOf, isHttpUrl, paramsFromUrl, splitUrl } from '../lib/url'
import type { KeyValue } from '../types/api'

const row = (id: string, key: string, value: string, enabled = true, description = ''): KeyValue => ({ id, key, value, enabled, description })

describe('url helpers', () => {
  it('builds a URL from enabled params only, encoding special characters', () => {
    const params = [row('a', 'q', 'a b&c'), row('b', 'off', 'x', false), row('c', '', 'ignored'), row('d', 'list', '1,2')]
    expect(buildUrl('https://x.dev/s', params)).toBe('https://x.dev/s?q=a%20b%26c&list=1,2')
    expect(buildUrl('https://x.dev/s', [])).toBe('https://x.dev/s')
  })

  it('splits a typed URL, tolerating half-typed input', () => {
    expect(splitUrl('https://x.dev/s?a=1&b&&c=%2')).toEqual({ base: 'https://x.dev/s', pairs: [{ key: 'a', value: '1' }, { key: 'b', value: '' }, { key: 'c', value: '%2' }] })
    expect(splitUrl('https://x.dev/s?')).toEqual({ base: 'https://x.dev/s', pairs: [] })
    expect(splitUrl('https://x.dev/s?q=a+b#frag')).toEqual({ base: 'https://x.dev/s', pairs: [{ key: 'q', value: 'a b' }] })
  })

  it('updates enabled params in order, keeps ids/descriptions and disabled rows', () => {
    let n = 0
    const current = [row('a', 'expand', 'x', true, 'Related'), row('b', 'locale', 'en', false)]
    const { base, params } = paramsFromUrl('https://x.dev/u?expand=y&page=2', current, () => `new${n++}`)
    expect(base).toBe('https://x.dev/u')
    expect(params).toEqual([
      row('a', 'expand', 'y', true, 'Related'),
      row('new0', 'page', '2'),
      row('b', 'locale', 'en', false),
    ])
  })

  it('accepts only absolute http(s) URLs', () => {
    expect(isHttpUrl('https://api.example.com/x')).toBe(true)
    expect(isHttpUrl('http://127.0.0.1:8001/ok')).toBe(true)
    expect(isHttpUrl('ftp://example.com')).toBe(false)
    expect(isHttpUrl('javascript:alert(1)')).toBe(false)
    expect(isHttpUrl('/relative/path')).toBe(false)
    expect(isHttpUrl('')).toBe(false)
  })

  it('extracts the host for messages', () => {
    expect(hostOf('https://down.invalid/health')).toBe('down.invalid')
    expect(hostOf('not a url')).toBe('not a url')
  })
})

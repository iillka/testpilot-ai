import type { KeyValue } from '../types/api'

const encode = (s: string) => encodeURIComponent(s).replace(/%2C/gi, ',')

function decode(s: string): string {
  try {
    return decodeURIComponent(s.replace(/\+/g, ' '))
  } catch {
    return s
  }
}

export function buildUrl(base: string, params: readonly KeyValue[]): string {
  const query = params
    .filter((p) => p.enabled && p.key.trim())
    .map((p) => `${encode(p.key)}=${encode(p.value)}`)
    .join('&')
  return query ? `${base}?${query}` : base
}

export function splitUrl(text: string): { base: string; pairs: { key: string; value: string }[] } {
  const noHash = text.split('#')[0]
  const q = noHash.indexOf('?')
  if (q === -1) return { base: noHash, pairs: [] }
  const pairs = noHash
    .slice(q + 1)
    .split('&')
    .filter((part) => part !== '')
    .map((part) => {
      const eq = part.indexOf('=')
      return eq === -1 ? { key: decode(part), value: '' } : { key: decode(part.slice(0, eq)), value: decode(part.slice(eq + 1)) }
    })
  return { base: noHash.slice(0, q), pairs }
}

export function paramsFromUrl(text: string, current: readonly KeyValue[], newId: () => string): { base: string; params: KeyValue[] } {
  const { base, pairs } = splitUrl(text)
  const enabled = current.filter((p) => p.enabled)
  const disabled = current.filter((p) => !p.enabled)
  const updated = pairs.map((pair, i) => (enabled[i] ? { ...enabled[i], ...pair } : { id: newId(), enabled: true, description: '', ...pair }))
  return { base, params: [...updated, ...disabled] }
}

export function isHttpUrl(text: string): boolean {
  try {
    const url = new URL(text)
    return (url.protocol === 'http:' || url.protocol === 'https:') && url.hostname !== ''
  } catch {
    return false
  }
}

export function hostOf(text: string): string {
  try {
    return new URL(text).hostname
  } catch {
    return text
  }
}

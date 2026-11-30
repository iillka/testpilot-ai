import { afterEach, describe, expect, it, vi } from 'vitest'
import { readPreference, writePreference } from '../lib/storage'

describe('preference storage', () => {
  afterEach(() => vi.restoreAllMocks())

  it('reads back what it wrote, and the fallback when nothing is saved', () => {
    expect(readPreference('k', 'default')).toBe('default')
    writePreference('k', 'value')
    expect(readPreference('k', 'default')).toBe('value')
  })

  it('falls back instead of crashing when storage is blocked', () => {
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => { throw new Error('blocked') })
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => { throw new Error('blocked') })
    expect(() => writePreference('k', 'value')).not.toThrow()
    expect(readPreference('k', 'default')).toBe('default')
  })
})

import { PREF_KEYS, readPreference, writePreference } from './storage'

export type Density = 'comfortable' | 'compact'

export function readDensity(): Density {
  return readPreference(PREF_KEYS.density, 'comfortable') === 'compact' ? 'compact' : 'comfortable'
}

export function setDensity(density: Density): void {
  document.documentElement.dataset.density = density
  writePreference(PREF_KEYS.density, density)
}

export function readReduceMotion(): boolean {
  return readPreference(PREF_KEYS.motion, 'auto') === 'reduce'
}

export function setReduceMotion(reduce: boolean): void {
  const style = document.documentElement.style
  for (const token of ['--t-fast', '--t-base', '--t-slow']) {
    if (reduce) style.setProperty(token, '0ms'); else style.removeProperty(token)
  }
  writePreference(PREF_KEYS.motion, reduce ? 'reduce' : 'auto')
}

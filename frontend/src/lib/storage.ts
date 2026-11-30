export function readPreference(key: string, fallback: string): string {
  try {
    return localStorage.getItem(key) ?? fallback
  } catch {
    return fallback
  }
}

export function writePreference(key: string, value: string): void {
  try {
    localStorage.setItem(key, value)
  } catch {
  }
}

export const PREF_KEYS = {
  theme: 'tp-theme',
  aiPanel: 'tp-ai',
  layout: 'tp-layout',
  density: 'tp-density',
  motion: 'tp-motion',
} as const

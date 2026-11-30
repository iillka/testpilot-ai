import { useCallback, useEffect, useMemo, useState, type ReactNode } from 'react'
import { useMediaQuery } from '../hooks/useMediaQuery'
import { ThemeContext, isThemePreference, type ThemePreference, type ThemeContextValue } from '../hooks/useTheme'
import { PREF_KEYS, readPreference, writePreference } from '../lib/storage'

function initialPreference(): ThemePreference {
  const fromUrl = new URLSearchParams(window.location.search).get('theme')
  if (isThemePreference(fromUrl)) return fromUrl
  const saved = readPreference(PREF_KEYS.theme, 'light')
  return isThemePreference(saved) ? saved : 'light'
}

export function ThemeProvider({ children }: { children: ReactNode }) {
  const [preference, setPreferenceState] = useState<ThemePreference>(initialPreference)
  const systemIsLight = useMediaQuery('(prefers-color-scheme: light)')
  const resolved = preference === 'system' ? (systemIsLight ? 'light' : 'dark') : preference

  useEffect(() => {
    document.documentElement.dataset.theme = resolved
  }, [resolved])

  const setPreference = useCallback((next: ThemePreference) => {
    setPreferenceState(next)
    writePreference(PREF_KEYS.theme, next)
  }, [])

  const value = useMemo<ThemeContextValue>(
    () => ({
      preference,
      resolved,
      setPreference,
      toggle: () => setPreference(resolved === 'dark' ? 'light' : 'dark'),
    }),
    [preference, resolved, setPreference],
  )

  return <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>
}

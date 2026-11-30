import { useEffect, useRef, useState, type ReactNode } from 'react'
import { useLocation, useNavigate } from 'react-router'
import { NARROW_QUERY, useMediaQuery } from '../hooks/useMediaQuery'
import { useTheme } from '../hooks/useTheme'
import { PREF_KEYS, readPreference, writePreference } from '../lib/storage'
import { PAGE_ROUTES, routeForPath } from '../routes'
import { AiPanel } from './AiPanel'
import { AssistantProvider } from './AssistantProvider'
import { CommandPalette, type PaletteCommand } from './CommandPalette'
import { Sidebar } from './Sidebar'
import { Topbar } from './Topbar'

export function AppShell({ children }: { children: ReactNode }) {
  const location = useLocation()
  const navigate = useNavigate()
  const { toggle: toggleTheme } = useTheme()
  const route = routeForPath(location.pathname)
  const narrow = useMediaQuery(NARROW_QUERY)

  const [booting, setBooting] = useState(true)
  const [navOpen, setNavOpen] = useState(false)
  const [paletteOpen, setPaletteOpen] = useState(false)
  const [aiOpen, setAiOpen] = useState(() => !narrow && readPreference(PREF_KEYS.aiPanel, 'open') === 'open')
  const contentRef = useRef<HTMLElement>(null)

  function setAi(open: boolean, remember = !narrow) {
    setAiOpen(open)
    if (remember) writePreference(PREF_KEYS.aiPanel, open ? 'open' : 'closed')
  }

  useEffect(() => {
    let second = 0
    const first = requestAnimationFrame(() => { second = requestAnimationFrame(() => setBooting(false)) })
    return () => { cancelAnimationFrame(first); cancelAnimationFrame(second) }
  }, [])

  useEffect(() => {
    document.title = `${route.title} · TestPilot AI`
    setNavOpen(false)
    if (narrow) setAiOpen(false)
    contentRef.current?.scrollTo?.({ top: 0 })
  }, [location.pathname])

  useEffect(() => {
    if (narrow) setAiOpen(false)
  }, [narrow])

  useEffect(() => {
    function onKeyDown(event: KeyboardEvent) {
      const mod = event.metaKey || event.ctrlKey
      const key = event.key.toLowerCase()
      if (mod && key === 'k') { event.preventDefault(); setPaletteOpen((o) => !o) }
      else if (mod && key === 'j') { event.preventDefault(); setAi(!aiOpen) }
      else if (event.key === 'Escape') { setPaletteOpen(false); setNavOpen(false) }
    }
    document.addEventListener('keydown', onKeyDown)
    return () => document.removeEventListener('keydown', onKeyDown)
  })

  const commands: PaletteCommand[] = [
    ...PAGE_ROUTES.map((r): PaletteCommand => ({ group: 'Pages', label: r.title, icon: r.icon, shortcut: r.shortcut, run: () => navigate(r.path) })),
    { group: 'Actions', label: 'Toggle theme', icon: 'moon', shortcut: '⌘⇧L', run: toggleTheme },
    { group: 'Actions', label: 'Toggle assistant', icon: 'ai-pulse', shortcut: '⌘J', run: () => setAi(!aiOpen) },
  ]

  const scrimOn = navOpen || paletteOpen || (aiOpen && narrow)
  function closeOverlays() {
    setNavOpen(false)
    setPaletteOpen(false)
    if (narrow) setAi(false)
  }

  const appClass = ['app', booting && 'booting', !aiOpen && 'ai-closed', navOpen && 'nav-open'].filter(Boolean).join(' ')

  return (
    <AssistantProvider onOpen={() => setAi(true)}>
      <div className={appClass} data-testid="app">
        <a className="skip-link" href="#main" onClick={(e) => { e.preventDefault(); contentRef.current?.focus() }}>Skip to main content</a>
        <Sidebar onNavigate={() => setNavOpen(false)} />
        <div className="main">
          <Topbar
            title={route.title}
            aiOpen={aiOpen}
            onOpenNav={() => setNavOpen(true)}
            onOpenPalette={() => setPaletteOpen(true)}
            onToggleAi={() => setAi(!aiOpen)}
          />
          <main id="main" className={route.fillsViewport ? 'content no-scroll' : 'content'} ref={contentRef} tabIndex={-1}>
            {children}
          </main>
        </div>
        <AiPanel open={aiOpen} route={route} onClose={() => setAi(false)} />
      </div>
      <div className={scrimOn ? 'scrim on' : 'scrim'} data-testid="scrim" onClick={closeOverlays} />
      {paletteOpen && <CommandPalette commands={commands} onClose={() => setPaletteOpen(false)} />}
    </AssistantProvider>
  )
}

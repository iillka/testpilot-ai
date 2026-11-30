import type { IconName } from './components/Icon'

export type PageId = 'dashboard' | 'workspace' | 'results' | 'history' | 'settings'

export interface PageRoute {
  id: PageId
  path: string
  title: string
  navLabel: string
  icon: IconName
  shortcut: string
  fillsViewport: boolean
  suggestions: string[]
}

export const PAGE_ROUTES: readonly PageRoute[] = [
  { id: 'dashboard', path: '/dashboard', title: 'Dashboard', navLabel: 'Dashboard', icon: 'dashboard', shortcut: 'G D', fillsViewport: false,
    suggestions: ['Why did failures spike on Nov 18?', 'Which endpoint is slowest?', 'Summarise this week'] },
  { id: 'workspace', path: '/workspace', title: 'API Workspace', navLabel: 'API Workspace', icon: 'workspace', shortcut: 'G W', fillsViewport: true,
    suggestions: ['Generate tests', 'Explain this response', 'Add an auth header'] },
  { id: 'results', path: '/results', title: 'Test Results', navLabel: 'Test Results', icon: 'results', shortcut: 'G T', fillsViewport: false,
    suggestions: ['Explain failing tests', 'Suggest more edge cases', 'Write a fix for #3'] },
  { id: 'history', path: '/history', title: 'Request History', navLabel: 'History', icon: 'history', shortcut: 'G H', fillsViewport: false,
    suggestions: ['Find all 5xx today', 'Compare with yesterday'] },
  { id: 'settings', path: '/settings', title: 'Settings', navLabel: 'Settings', icon: 'settings', shortcut: 'G S', fillsViewport: false,
    suggestions: ['Which model should I use?', 'How is my API key stored?'] },
]

export const DEFAULT_ROUTE = PAGE_ROUTES[0]

export function routeForPath(pathname: string): PageRoute {
  return PAGE_ROUTES.find((r) => pathname === r.path || pathname.startsWith(r.path + '/')) ?? DEFAULT_ROUTE
}

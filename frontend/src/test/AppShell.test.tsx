import { act, screen, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { NARROW_QUERY } from '../hooks/useMediaQuery'
import { PAGE_ROUTES } from '../routes'
import { setMediaQuery } from './matchMedia'
import { renderApp } from './renderApp'

const app = () => screen.getByTestId('app')
const nav = () => screen.getByRole('navigation', { name: 'Main' })
const assistant = () => within(screen.getByRole('complementary', { name: 'AI assistant' }))

describe('routing', () => {
  it('redirects "/" to the dashboard', () => {
    renderApp('/')
    expect(screen.getByRole('heading', { level: 1, name: 'Dashboard' })).toBeInTheDocument()
    expect(within(nav()).getByRole('link', { name: 'Dashboard' })).toHaveAttribute('aria-current', 'page')
    expect(document.title).toBe('Dashboard · TestPilot AI')
  })

  it('redirects unknown paths to the dashboard', () => {
    renderApp('/does-not-exist')
    expect(screen.getByRole('heading', { level: 1, name: 'Dashboard' })).toBeInTheDocument()
  })

  it('opens every page from the sidebar and updates the title and top bar', async () => {
    const { user } = renderApp('/')
    for (const route of PAGE_ROUTES) {
      await user.click(within(nav()).getByRole('link', { name: route.navLabel }))
      expect(within(nav()).getByRole('link', { name: route.navLabel })).toHaveAttribute('aria-current', 'page')
      expect(document.title).toBe(`${route.title} · TestPilot AI`)
      expect(within(screen.getByRole('banner')).getByText(route.title)).toBeInTheDocument()
    }
  })

  it('lets only the workspace fill the viewport', () => {
    renderApp('/workspace')
    expect(screen.getByRole('main')).toHaveClass('content', 'no-scroll')
  })
})

describe('deliberate changes from the prototype', () => {
  it('hides workspace switcher, collections and environment pill and shows "Local user"', () => {
    renderApp('/')
    expect(screen.queryByText('Collections')).not.toBeInTheDocument()
    expect(screen.queryByText(/Acme Platform/)).not.toBeInTheDocument()
    expect(screen.queryByTitle('Environment')).not.toBeInTheDocument()
    expect(screen.getByText('Local user')).toBeInTheDocument()
  })
})

describe('assistant panel', () => {
  it('is open by default and remembers being closed', async () => {
    const { user, unmount } = renderApp('/')
    expect(app()).not.toHaveClass('ai-closed')
    await user.click(screen.getByRole('button', { name: 'Close assistant' }))
    expect(app()).toHaveClass('ai-closed')
    expect(screen.getByRole('button', { name: /Assistant/ })).toHaveAttribute('aria-pressed', 'false')
    expect(localStorage.getItem('tp-ai')).toBe('closed')

    unmount()
    renderApp('/')
    expect(app()).toHaveClass('ai-closed')
  })

  it('makes the collapsed panel inert so keyboard focus cannot enter it', async () => {
    const { user } = renderApp('/')
    await user.click(screen.getByRole('button', { name: 'Close assistant' }))
    expect(document.getElementById('aiPanel')).toHaveAttribute('inert')
  })

  it('toggles with Ctrl+J', async () => {
    const { user } = renderApp('/')
    await user.keyboard('{Control>}j{/Control}')
    expect(app()).toHaveClass('ai-closed')
    await user.keyboard('{Control>}j{/Control}')
    expect(app()).not.toHaveClass('ai-closed')
  })

  it('is labelled as mock data', () => {
    renderApp('/')
    expect(screen.getByText('mock data')).toBeInTheDocument()
  })

  it('answers a suggestion with a canned reply after a "thinking" state', async () => {
    const { user } = renderApp('/dashboard')
    await user.click(screen.getByRole('button', { name: 'Which endpoint is slowest?' }))
    expect(screen.getByText('Thinking…')).toBeInTheDocument()
    expect(await screen.findByText(/has the highest p95/, {}, { timeout: 3000 })).toBeInTheDocument()
    expect(screen.queryByText('Thinking…')).not.toBeInTheDocument()
  })

  it('sends a typed question with Enter and keeps Shift+Enter for new lines', async () => {
    const { user } = renderApp('/')
    const box = screen.getByLabelText('Ask the assistant')
    await user.type(box, 'first line{Shift>}{Enter}{/Shift}second')
    expect(box).toHaveValue('first line\nsecond')
    await user.keyboard('{Enter}')
    expect(box).toHaveValue('')
    expect(await screen.findByText(/This is mock data/, {}, { timeout: 3000 })).toBeInTheDocument()
  })

  it('ignores an empty question', async () => {
    const { user } = renderApp('/')
    const before = document.querySelectorAll('.msg').length
    await user.click(screen.getByRole('button', { name: 'Send' }))
    expect(document.querySelectorAll('.msg')).toHaveLength(before)
  })

  it('jumps to Test Results from a message action', async () => {
    const { user } = renderApp('/')
    await user.click(screen.getByRole('button', { name: 'Review tests' }))
    expect(screen.getByRole('heading', { level: 1, name: 'Test results' })).toBeInTheDocument()
  })

  it('shows page-specific suggestions', () => {
    renderApp('/workspace')
    expect(assistant().getByRole('button', { name: 'Generate tests' })).toBeInTheDocument()
    expect(assistant().queryByRole('button', { name: 'Which endpoint is slowest?' })).not.toBeInTheDocument()
  })
})

describe('narrow screens (≤ 1100px)', () => {
  it('starts with the assistant closed and opens it as an overlay with a scrim', async () => {
    setMediaQuery(NARROW_QUERY, true)
    const { user } = renderApp('/')
    expect(app()).toHaveClass('ai-closed')
    expect(screen.getByTestId('scrim')).not.toHaveClass('on')

    await user.click(screen.getByRole('button', { name: /Assistant/ }))
    expect(screen.getByTestId('scrim')).toHaveClass('on')

    await user.click(screen.getByTestId('scrim'))
    expect(app()).toHaveClass('ai-closed')
    expect(localStorage.getItem('tp-ai')).toBeNull()
  })

  it('closes the open assistant when the window becomes narrow', () => {
    renderApp('/')
    expect(app()).not.toHaveClass('ai-closed')
    act(() => setMediaQuery(NARROW_QUERY, true))
    expect(app()).toHaveClass('ai-closed')
  })

  it('opens the navigation drawer and closes it after choosing a page', async () => {
    setMediaQuery(NARROW_QUERY, true)
    const { user } = renderApp('/')
    await user.click(screen.getByRole('button', { name: 'Open navigation' }))
    expect(app()).toHaveClass('nav-open')
    await user.click(within(nav()).getByRole('link', { name: 'History' }))
    expect(app()).not.toHaveClass('nav-open')
    expect(screen.getByRole('heading', { level: 1, name: 'Request history' })).toBeInTheDocument()
  })
})

describe('command palette', () => {
  it('opens from the top bar button and closes with Escape', async () => {
    const { user } = renderApp('/')
    await user.click(screen.getByRole('button', { name: 'Search and run commands' }))
    expect(screen.getByRole('dialog', { name: 'Command palette' })).toBeInTheDocument()
    expect(screen.getByLabelText('Search commands')).toHaveFocus()
    await user.keyboard('{Escape}')
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  })

  it('opens with Ctrl+K, filters, and runs the chosen page with Enter', async () => {
    const { user } = renderApp('/')
    await user.keyboard('{Control>}k{/Control}')
    await user.type(screen.getByLabelText('Search commands'), 'hist')
    expect(screen.getAllByRole('option')).toHaveLength(1)
    await user.keyboard('{Enter}')
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(screen.getByRole('heading', { level: 1, name: 'Request history' })).toBeInTheDocument()
  })

  it('moves the selection with the arrow keys and never past the ends', async () => {
    const { user } = renderApp('/')
    await user.keyboard('{Control>}k{/Control}')
    const selected = () => screen.getAllByRole('option').findIndex((o) => o.getAttribute('aria-selected') === 'true')
    expect(selected()).toBe(0)
    await user.keyboard('{ArrowUp}')
    expect(selected()).toBe(0)
    await user.keyboard('{ArrowDown}{ArrowDown}')
    expect(selected()).toBe(2)
    await user.keyboard('{Enter}')
    expect(screen.getByRole('heading', { level: 1, name: 'Test results' })).toBeInTheDocument()
  })

  it('says so when nothing matches, and Enter then does nothing', async () => {
    const { user } = renderApp('/')
    await user.keyboard('{Control>}k{/Control}')
    await user.type(screen.getByLabelText('Search commands'), 'zzz')
    expect(screen.getByText('No matches for “zzz”')).toBeInTheDocument()
    await user.keyboard('{Enter}')
    expect(screen.getByRole('heading', { level: 1, name: 'Dashboard' })).toBeInTheDocument()
  })

  it('can toggle the assistant', async () => {
    const { user } = renderApp('/')
    await user.keyboard('{Control>}k{/Control}')
    await user.type(screen.getByLabelText('Search commands'), 'assistant')
    await user.keyboard('{Enter}')
    expect(app()).toHaveClass('ai-closed')
  })
})

describe('Keyboard access', () => {
  it('the first Tab reaches "Skip to main content", which moves focus past the sidebar', async () => {
    const { user } = renderApp('/settings')
    await user.tab()
    const skip = screen.getByRole('link', { name: 'Skip to main content' })
    expect(skip).toHaveFocus()
    await user.keyboard('{Enter}')
    expect(screen.getByRole('main')).toHaveFocus()
  })
})

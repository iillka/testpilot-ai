import { screen, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { renderApp } from './renderApp'

const main = () => within(screen.getByRole('main'))
const urlBox = () => screen.getByRole('textbox', { name: 'Request URL' }) as HTMLInputElement

afterEach(() => vi.restoreAllMocks())

describe('Workspace (no backend needed)', () => {
  it('masks secrets on the Authorization tab and says they are never saved or sent to AI', async () => {
    const { user } = renderApp('/workspace')
    await user.click(screen.getByRole('tab', { name: 'Authorization' }))
    await user.selectOptions(screen.getByLabelText('Type'), 'bearer')
    const token = screen.getByLabelText('Token')
    expect(token).toHaveAttribute('type', 'password')
    expect(token).toHaveAccessibleDescription('Never saved to history or sent to AI.')
    await user.selectOptions(screen.getByLabelText('Type'), 'basic')
    expect(screen.getByLabelText('Password')).toHaveAttribute('type', 'password')
    await user.selectOptions(screen.getByLabelText('Type'), 'oauth2')
    expect(screen.getByText(/planned after the MVP/)).toBeInTheDocument()
  })

  it('starts a blank request from the + button', async () => {
    const { user } = renderApp('/workspace')
    await user.type(urlBox(), 'https://api.example.com/items')
    await user.click(screen.getByRole('button', { name: 'New request' }))
    expect(urlBox().value).toBe('')
    expect(screen.getByText('Untitled request')).toBeInTheDocument()
    expect(main().getByRole('heading', { name: 'No response yet' })).toBeInTheDocument()
  })

  it('switches and remembers the layout', async () => {
    const { user, container } = renderApp('/workspace')
    await user.click(main().getByRole('button', { name: 'Layout' }))
    expect(container.querySelector('.ws-split')).toHaveClass('side')
    expect(localStorage.getItem('tp-layout')).toBe('side')
  })
})

describe('Settings (no backend needed)', () => {
  it('changes the theme from the Appearance picker', async () => {
    const { user } = renderApp('/settings')
    await user.click(screen.getByRole('radio', { name: 'Dark' }))
    expect(document.documentElement.dataset.theme).toBe('dark')
    expect(screen.getByRole('radio', { name: 'Dark' })).toHaveAttribute('aria-checked', 'true')
    expect(localStorage.getItem('tp-theme')).toBe('dark')
  })

  it('applies and saves density, layout and reduced motion', async () => {
    const { user } = renderApp('/settings')
    await user.click(main().getByRole('button', { name: 'Compact' }))
    expect(document.documentElement.dataset.density).toBe('compact')
    expect(localStorage.getItem('tp-density')).toBe('compact')
    await user.click(main().getByRole('button', { name: 'Side by side' }))
    expect(localStorage.getItem('tp-layout')).toBe('side')
    await user.click(screen.getByRole('switch', { name: 'Reduce motion' }))
    expect(document.documentElement.style.getPropertyValue('--t-base')).toBe('0ms')
    await user.click(screen.getByRole('switch', { name: 'Reduce motion' }))
    expect(document.documentElement.style.getPropertyValue('--t-base')).toBe('')
    expect(localStorage.getItem('tp-motion')).toBe('auto')
  })

  it('lists only shortcuts that actually work', () => {
    renderApp('/settings')
    const shortcuts = main().getByRole('region', { name: 'Keyboard shortcuts' })
    expect(shortcuts).toHaveTextContent('Command palette')
    expect(shortcuts).not.toHaveTextContent(/New request|Generate tests/)
  })
})

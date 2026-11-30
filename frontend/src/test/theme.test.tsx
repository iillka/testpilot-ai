import { act, screen } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'
import { setMediaQuery } from './matchMedia'
import { renderApp } from './renderApp'

const theme = () => document.documentElement.dataset.theme
const toggleButton = () => screen.getByRole('button', { name: 'Toggle theme' })

describe('theme', () => {
  afterEach(() => window.history.replaceState(null, '', '/'))

  it('defaults to light', () => {
    renderApp('/')
    expect(theme()).toBe('light')
    expect(toggleButton()).toHaveAttribute('data-tip', 'Switch to dark')
  })

  it('toggles to dark from the sidebar and saves the choice', async () => {
    const { user } = renderApp('/')
    await user.click(toggleButton())
    expect(theme()).toBe('dark')
    expect(localStorage.getItem('tp-theme')).toBe('dark')
    expect(toggleButton()).toHaveAttribute('data-tip', 'Switch to light')
  })

  it('restores a saved dark preference', () => {
    localStorage.setItem('tp-theme', 'dark')
    renderApp('/')
    expect(theme()).toBe('dark')
  })

  it('ignores an invalid saved value', () => {
    localStorage.setItem('tp-theme', 'purple')
    renderApp('/')
    expect(theme()).toBe('light')
  })

  it('follows the operating system when set to "system", live', () => {
    localStorage.setItem('tp-theme', 'system')
    setMediaQuery('(prefers-color-scheme: light)', false)
    renderApp('/')
    expect(theme()).toBe('dark')
    act(() => setMediaQuery('(prefers-color-scheme: light)', true))
    expect(theme()).toBe('light')
  })

  it('lets ?theme= in the URL override the saved choice (for screenshots)', () => {
    localStorage.setItem('tp-theme', 'light')
    window.history.replaceState(null, '', '/?theme=dark')
    renderApp('/')
    expect(theme()).toBe('dark')
  })

  it('can be toggled from the command palette', async () => {
    const { user } = renderApp('/')
    await user.keyboard('{Control>}k{/Control}')
    await user.type(screen.getByLabelText('Search commands'), 'theme')
    await user.keyboard('{Enter}')
    expect(theme()).toBe('dark')
  })
})

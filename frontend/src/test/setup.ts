import '@testing-library/jest-dom/vitest'
import { cleanup } from '@testing-library/react'
import { afterEach, beforeEach, vi } from 'vitest'
import { installMatchMedia, resetMediaQueries } from './matchMedia'

installMatchMedia()

beforeEach(() => {
  vi.stubGlobal('fetch', () => Promise.reject(new TypeError('No network in tests: use fakeBackend()')))
  localStorage.clear()
  delete document.documentElement.dataset.theme
  resetMediaQueries()
})

afterEach(() => {
  cleanup()
})

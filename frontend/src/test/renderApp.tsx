import { render } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import App from '../App'
import { ThemeProvider } from '../components/ThemeProvider'
import { ToastProvider } from '../components/ToastProvider'

export function renderApp(path = '/') {
  const user = userEvent.setup()
  const view = render(
    <MemoryRouter initialEntries={[path]}>
      <ThemeProvider>
        <ToastProvider>
          <App />
        </ToastProvider>
      </ThemeProvider>
    </MemoryRouter>,
  )
  return { user, ...view }
}

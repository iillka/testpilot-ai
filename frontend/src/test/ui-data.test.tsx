import { act, fireEvent, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { useState } from 'react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { CodeEditor } from '../components/ui/CodeEditor'
import { CodeViewer } from '../components/ui/CodeViewer'
import { KeyValueEditor, type KeyValueRow } from '../components/ui/KeyValueEditor'
import { TOAST_FADE_MS, TOAST_VISIBLE_MS, ToastProvider } from '../components/ToastProvider'
import { useToast } from '../hooks/useToast'
import { isWriteMethod, statusText, statusTone } from '../lib/http'
import { renderApp } from './renderApp'

describe('KeyValueEditor', () => {
  let latest: KeyValueRow[] = []
  function Harness({ initial, withDescription = false }: { initial: KeyValueRow[]; withDescription?: boolean }) {
    const [rows, setRows] = useState(initial)
    latest = rows
    return <KeyValueEditor itemLabel="Header" rows={rows} onChange={setRows} withDescription={withDescription} />
  }
  const accept: KeyValueRow = { id: 'a', enabled: true, key: 'Accept', value: 'application/json' }

  it('shows each row and the empty "new" row', () => {
    render(<Harness initial={[accept]} />)
    expect(screen.getByRole('textbox', { name: 'Header 1 name' })).toHaveValue('Accept')
    expect(screen.getByRole('textbox', { name: 'Accept value' })).toHaveValue('application/json')
    expect(screen.getByRole('textbox', { name: 'New header name' })).toHaveValue('')
    expect(screen.queryByRole('columnheader', { name: 'Description' })).not.toBeInTheDocument()
  })

  it('edits a value', async () => {
    const user = userEvent.setup()
    render(<Harness initial={[accept]} />)
    const value = screen.getByRole('textbox', { name: 'Accept value' })
    await user.clear(value)
    await user.type(value, 'text/plain')
    expect(latest[0].value).toBe('text/plain')
  })

  it('unticking keeps the row but marks it off (struck through, not sent)', async () => {
    const user = userEvent.setup()
    render(<Harness initial={[accept]} />)
    await user.click(screen.getByRole('checkbox', { name: 'Send Accept' }))
    expect(latest[0].enabled).toBe(false)
    expect(screen.getByRole('textbox', { name: 'Accept value' }).closest('tr')).toHaveClass('off')
  })

  it('typing in the new row creates a row and keeps the cursor there', async () => {
    const user = userEvent.setup()
    render(<Harness initial={[]} />)
    await user.type(screen.getByRole('textbox', { name: 'New header name' }), 'X-Trace')
    expect(latest).toHaveLength(1)
    expect(latest[0]).toMatchObject({ key: 'X-Trace', value: '', enabled: true })
    const created = screen.getByRole('textbox', { name: 'Header 1 name' })
    expect(created).toHaveFocus()
    expect(created).toHaveValue('X-Trace')
    expect(screen.getByRole('textbox', { name: 'New header name' })).toHaveValue('')
  })

  it('starting in the new value field creates a row with that value', async () => {
    const user = userEvent.setup()
    render(<Harness initial={[]} />)
    await user.type(screen.getByRole('textbox', { name: 'New header value' }), 'abc')
    expect(latest[0]).toMatchObject({ key: '', value: 'abc' })
  })

  it('removes exactly the row whose trash button is clicked', async () => {
    const user = userEvent.setup()
    const other: KeyValueRow = { id: 'b', enabled: true, key: 'X-Trace', value: '1' }
    render(<Harness initial={[accept, other]} />)
    await user.click(screen.getByRole('button', { name: 'Remove Accept' }))
    expect(latest).toEqual([other])
    expect(screen.queryByRole('textbox', { name: 'Accept value' })).not.toBeInTheDocument()
  })

  it('keeps a row whose fields are emptied (only the trash button deletes)', async () => {
    const user = userEvent.setup()
    render(<><Harness initial={[accept]} /><button>elsewhere</button></>)
    await user.clear(screen.getByRole('textbox', { name: 'Accept value' }))
    await user.clear(screen.getByRole('textbox', { name: 'Header 1 name' }))
    await user.click(screen.getByRole('button', { name: 'elsewhere' }))
    expect(latest).toHaveLength(1)
  })

  it('shows and edits descriptions when enabled', async () => {
    const user = userEvent.setup()
    render(<Harness withDescription initial={[{ ...accept, description: '' }]} />)
    expect(screen.getByRole('columnheader', { name: 'Description' })).toBeInTheDocument()
    await user.type(screen.getByRole('textbox', { name: 'Accept description' }), 'format')
    expect(latest[0].description).toBe('format')
  })
})

describe('CodeViewer', () => {
  it('pretty-prints JSON with colour classes and line numbers', () => {
    const value = { id: 1, name: 'x', ok: true, none: null, list: [1, 2], empty: {}, nothing: [] }
    const { container } = render(<CodeViewer label="Response body" json={value} />)
    const pre = screen.getByLabelText('Response body')
    expect(pre.textContent).toBe(JSON.stringify(value, null, 2))
    expect(container.querySelector('.j-k')).toHaveTextContent('"id"')
    expect(container.querySelector('.j-n')).toHaveTextContent('1')
    expect(container.querySelector('.j-s')).toHaveTextContent('"x"')
    expect(container.querySelector('.j-b')).toHaveTextContent('true')
    expect(container.querySelector('.j-z')).toHaveTextContent('null')
    const lines = JSON.stringify(value, null, 2).split('\n').length
    expect(container.querySelector('.gutter')?.textContent?.split('\n')).toHaveLength(lines)
  })

  it('escapes special characters in strings and keys exactly like JSON', () => {
    const value = { 'quote"key': 'line\nbreak "and" \\ backslash' }
    render(<CodeViewer label="Body" json={value} />)
    expect(screen.getByLabelText('Body').textContent).toBe(JSON.stringify(value, null, 2))
  })

  it('shows HTML inside a response as text, never as markup', () => {
    const { container } = render(<CodeViewer label="Body" json={{ html: '<img src=x onerror=alert(1)>' }} />)
    expect(container.querySelector('img')).toBeNull()
    expect(screen.getByLabelText('Body')).toHaveTextContent('<img src=x onerror=alert(1)>')
  })

  it('shows plain text bodies as they are', () => {
    const { container } = render(<CodeViewer label="Body" text={'<html>\n</html>'} />)
    expect(screen.getByLabelText('Body').textContent).toBe('<html>\n</html>')
    expect(container.querySelector('.gutter')?.textContent).toBe('1\n2')
  })

  it('renders top-level scalars', () => {
    render(<CodeViewer label="Body" json={'just a string'} />)
    expect(screen.getByLabelText('Body').textContent).toBe('"just a string"')
  })
})

describe('CodeEditor', () => {
  it('edits text and numbers at least ten lines', async () => {
    const user = userEvent.setup()
    const onChange = vi.fn()
    const { container } = render(<CodeEditor label="JSON body" value="{}" onChange={onChange} />)
    expect(container.querySelector('.gutter')?.textContent?.split('\n')).toHaveLength(10)
    await user.type(screen.getByRole('textbox', { name: 'JSON body' }), 'a')
    expect(onChange).toHaveBeenCalledWith('{}a')
  })

  it('grows the line numbers with the content', () => {
    const { container } = render(<CodeEditor label="JSON body" value={Array(12).fill('x').join('\n')} onChange={() => {}} />)
    expect(container.querySelector('.gutter')?.textContent?.split('\n')).toHaveLength(12)
  })
})

describe('toasts', () => {
  afterEach(() => vi.useRealTimers())

  function Trigger() {
    const toast = useToast()
    return (
      <>
        <button onClick={() => toast('Saved')}>ok</button>
        <button onClick={() => toast('Run failed', 'fail')}>bad</button>
      </>
    )
  }

  it('shows a message, fades it out and removes it on the prototype timing', () => {
    vi.useFakeTimers()
    render(<ToastProvider><Trigger /></ToastProvider>)
    fireEvent.click(screen.getByRole('button', { name: 'ok' }))
    const toast = screen.getByText('Saved').closest('.toast')!
    expect(toast).toHaveAttribute('data-kind', 'pass')
    expect(toast).not.toHaveClass('out')
    act(() => vi.advanceTimersByTime(TOAST_VISIBLE_MS))
    expect(toast).toHaveClass('out')
    act(() => vi.advanceTimersByTime(TOAST_FADE_MS))
    expect(screen.queryByText('Saved')).not.toBeInTheDocument()
  })

  it('stacks several toasts in a live region, each with its own kind', () => {
    render(<ToastProvider><Trigger /></ToastProvider>)
    fireEvent.click(screen.getByRole('button', { name: 'ok' }))
    fireEvent.click(screen.getByRole('button', { name: 'bad' }))
    const region = screen.getByRole('status')
    expect(region).toHaveAttribute('aria-live', 'polite')
    expect(region.querySelectorAll('.toast')).toHaveLength(2)
    expect(screen.getByText('Run failed').closest('.toast')).toHaveAttribute('data-kind', 'fail')
  })

  it('throws a clear error when used outside the provider', () => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    expect(() => render(<Trigger />)).toThrow('useToast must be used inside <ToastProvider>')
    vi.restoreAllMocks()
  })
})

describe('http helpers', () => {
  it.each([[100, 'pass'], [204, 'pass'], [301, 'info'], [399, 'info'], [400, 'warn'], [499, 'warn'], [500, 'fail']] as const)(
    'statusTone(%i) = %s', (status, tone) => expect(statusTone(status)).toBe(tone),
  )

  it('knows common reason phrases and returns "" for unknown codes', () => {
    expect(statusText(429)).toBe('Too Many Requests')
    expect(statusText(299)).toBe('')
  })

  it('treats everything except GET as a write method (extra confirmation)', () => {
    expect(isWriteMethod('GET')).toBe(false)
    expect(['POST', 'PUT', 'PATCH', 'DELETE'].every((m) => isWriteMethod(m as 'POST'))).toBe(true)
  })
})

describe('component gallery (development only)', () => {
  it('renders outside the app shell with every section', async () => {
    renderApp('/dev/components')
    expect(await screen.findByRole('heading', { level: 1, name: 'Component gallery' })).toBeInTheDocument()
    for (const name of ['Buttons', 'Status', 'Form controls', 'Tabs, key-value editor, code', 'Feedback']) {
      expect(screen.getByRole('region', { name })).toBeInTheDocument()
    }
    expect(screen.queryByRole('navigation')).not.toBeInTheDocument()
  })
})

describe('ActivityChart axis', () => {
  it('picks a readable step: 100 for hundreds (prototype), 1 for a handful of tests', async () => {
    const { niceStep } = await import('../components/ActivityChart')
    expect(niceStep(380)).toBe(100)
    expect(niceStep(3)).toBe(1)
    expect(niceStep(0)).toBe(1)
    expect(niceStep(37)).toBe(10)
    expect(niceStep(70)).toBe(20)
  })
})

describe('ActivityChart latency line', () => {
  it('breaks the line where there were no requests instead of drawing 0 ms', async () => {
    const { lineSegments, ActivityChart } = await import('../components/ActivityChart')
    expect(lineSegments([null, 40, 60, null, 90, null])).toEqual([{ start: 1, values: [40, 60] }, { start: 4, values: [90] }])
    expect(lineSegments([null, null])).toEqual([])

    const { container } = render(
      <ActivityChart days={['Today 14:00', 'Today 15:00', 'Today 16:00']} passed={[0, 1, 0]} failed={[0, 0, 1]} latencyP95={[null, 40, null]} unit="hour" />,
    )
    expect(container.querySelectorAll('polyline.line')).toHaveLength(1)
    expect(screen.getByRole('img')).toHaveAccessibleName('Tests passed and failed per hour from Today 14:00 to Today 16:00, with p95 latency')
    fireEvent.mouseEnter(container.querySelector('.chart .bars g[data-i="0"]')!)
    expect(container.querySelector('.chart-tip')).toHaveTextContent('p95 no requests')
    fireEvent.mouseEnter(container.querySelector('.chart .bars g[data-i="1"]')!)
    expect(container.querySelector('.chart-tip')).toHaveTextContent('p95 40 ms')
    const table = screen.getByRole('table', { name: 'Tests and p95 latency per hour' })
    expect(within(table).getAllByRole('row').map((r) => r.textContent)).toEqual([
      'HourPassedFailedp95', 'Today 14:0000no requests', 'Today 15:001040 ms', 'Today 16:0001no requests'])
  })
})

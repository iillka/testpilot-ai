import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { useState, type FormEvent } from 'react'
import { MemoryRouter } from 'react-router'
import { describe, expect, it, vi } from 'vitest'
import { Button, ButtonLink } from '../components/ui/Button'
import { Card } from '../components/ui/Card'
import { Checkbox } from '../components/ui/Checkbox'
import { Chip } from '../components/ui/Chip'
import { EmptyState } from '../components/ui/EmptyState'
import { Field } from '../components/ui/Field'
import { Input } from '../components/ui/Input'
import { MethodBadge } from '../components/ui/MethodBadge'
import { Pill, StatusPill } from '../components/ui/Pill'
import { SegmentedControl } from '../components/ui/SegmentedControl'
import { Select } from '../components/ui/Select'
import { Skeleton } from '../components/ui/Skeleton'
import { Switch } from '../components/ui/Switch'
import { TabPanel, Tabs } from '../components/ui/Tabs'
import { Tag } from '../components/ui/Tag'

describe('Button', () => {
  it('builds the prototype classes and defaults to type="button"', () => {
    render(<Button variant="primary" size="sm" icon="send">Send</Button>)
    const button = screen.getByRole('button', { name: 'Send' })
    expect(button).toHaveClass('btn', 'btn-primary', 'btn-sm')
    expect(button).toHaveAttribute('type', 'button')
    expect(button.querySelector('[data-icon="send"]')).toHaveClass('icon', 'icon-sm')
  })

  it('becomes a square icon button with a tooltip when it has no text', () => {
    render(<Button variant="ghost" icon="copy" tooltip="Copy" aria-label="Copy response" />)
    const button = screen.getByRole('button', { name: 'Copy response' })
    expect(button).toHaveClass('btn-ghost', 'btn-icon', 'tooltip')
    expect(button).toHaveAttribute('data-tip', 'Copy')
  })

  it('calls onClick, but not while loading', async () => {
    const user = userEvent.setup()
    const onClick = vi.fn()
    const { rerender } = render(<Button onClick={onClick}>Run</Button>)
    await user.click(screen.getByRole('button', { name: 'Run' }))
    expect(onClick).toHaveBeenCalledTimes(1)

    rerender(<Button onClick={onClick} loading>Run</Button>)
    const button = screen.getByRole('button', { name: 'Run' })
    expect(button).toHaveClass('loading')
    expect(button).toHaveAttribute('aria-busy', 'true')
    await user.click(button)
    expect(onClick).toHaveBeenCalledTimes(1)
  })

  it('does not submit its form while loading', async () => {
    const user = userEvent.setup()
    const onSubmit = vi.fn((e: FormEvent) => e.preventDefault())
    render(<form onSubmit={onSubmit}><Button type="submit" loading>Save</Button></form>)
    await user.click(screen.getByRole('button', { name: 'Save' }))
    expect(onSubmit).not.toHaveBeenCalled()
  })

  it('ButtonLink renders a link styled as a button', () => {
    render(<MemoryRouter><ButtonLink to="/workspace" variant="primary" icon="plus">New request</ButtonLink></MemoryRouter>)
    const link = screen.getByRole('link', { name: 'New request' })
    expect(link).toHaveAttribute('href', '/workspace')
    expect(link).toHaveClass('btn', 'btn-primary')
  })
})

describe('Field, Input and Select', () => {
  it('connects the label and hint to the control', () => {
    render(
      <Field label="Base URL" hint="Only authorised APIs.">
        {({ id, describedBy }) => <Input id={id} aria-describedby={describedBy} mono />}
      </Field>,
    )
    const input = screen.getByLabelText('Base URL')
    expect(input).toHaveClass('input', 'mono')
    expect(input).toHaveAccessibleDescription('Only authorised APIs.')
  })

  it('has no description when there is no hint', () => {
    render(<Field label="Name">{({ id, describedBy }) => <Input id={id} aria-describedby={describedBy} />}</Field>)
    expect(screen.getByLabelText('Name')).not.toHaveAttribute('aria-describedby')
  })

  it('Select renders its options and reports changes', async () => {
    const user = userEvent.setup()
    const onChange = vi.fn()
    render(<Select aria-label="Method" value="GET" onChange={onChange} options={[{ value: 'GET', label: 'GET' }, { value: 'POST', label: 'POST' }]} />)
    expect(screen.getAllByRole('option')).toHaveLength(2)
    await user.selectOptions(screen.getByLabelText('Method'), 'POST')
    expect(onChange).toHaveBeenCalled()
  })
})

describe('Tabs', () => {
  function Harness() {
    const [tab, setTab] = useState<'a' | 'b' | 'c'>('a')
    return (
      <>
        <Tabs label="Request" idPrefix="t" value={tab} onChange={setTab}
          tabs={[{ id: 'a', label: 'Params', count: 2 }, { id: 'b', label: 'Headers', count: 0 }, { id: 'c', label: 'Body' }]}>
          <span>extra</span>
        </Tabs>
        <TabPanel idPrefix="t" value={tab}>panel {tab}</TabPanel>
      </>
    )
  }

  it('marks the selected tab and links it to the panel', () => {
    render(<Harness />)
    const params = screen.getByRole('tab', { name: 'Params 2' })
    expect(params).toHaveAttribute('aria-selected', 'true')
    expect(screen.getByRole('tabpanel', { name: 'Params 2' })).toHaveTextContent('panel a')
    expect(screen.getByRole('tab', { name: 'Headers' })).toBeInTheDocument()
    expect(screen.getByText('extra')).toBeInTheDocument()
  })

  it('switches on click', async () => {
    const user = userEvent.setup()
    render(<Harness />)
    await user.click(screen.getByRole('tab', { name: 'Body' }))
    expect(screen.getByRole('tabpanel')).toHaveTextContent('panel c')
  })

  it('supports arrow keys, wrapping, Home and End, with only the selected tab focusable', async () => {
    const user = userEvent.setup()
    render(<Harness />)
    const tabs = screen.getAllByRole('tab')
    expect(tabs.map((t) => t.tabIndex)).toEqual([0, -1, -1])
    tabs[0].focus()
    await user.keyboard('{ArrowRight}')
    expect(screen.getByRole('tab', { name: 'Headers' })).toHaveFocus()
    expect(screen.getByRole('tabpanel')).toHaveTextContent('panel b')
    await user.keyboard('{End}')
    expect(screen.getByRole('tabpanel')).toHaveTextContent('panel c')
    await user.keyboard('{ArrowRight}')
    expect(screen.getByRole('tabpanel')).toHaveTextContent('panel a')
    await user.keyboard('{ArrowLeft}')
    expect(screen.getByRole('tabpanel')).toHaveTextContent('panel c')
    await user.keyboard('{Home}')
    expect(screen.getByRole('tabpanel')).toHaveTextContent('panel a')
  })
})

describe('status display', () => {
  it('Pill uses the tone class and an optional dot', () => {
    const { container } = render(<><Pill tone="fail">failed</Pill><Pill tone="neutral" dot={false}>pending</Pill></>)
    const [fail, pending] = container.querySelectorAll('.pill')
    expect(fail).toHaveClass('pill-fail')
    expect(fail.querySelector('.dot')).not.toBeNull()
    expect(pending.querySelector('.dot')).toBeNull()
  })

  it.each([
    [200, 'pill-pass', '200 OK'],
    [304, 'pill-info', '304 Not Modified'],
    [404, 'pill-warn', '404 Not Found'],
    [500, 'pill-fail', '500 Server Error'],
    [599, 'pill-fail', '599'],
  ])('StatusPill %i → %s "%s"', (status, cls, text) => {
    const { container } = render(<StatusPill status={status} />)
    expect(container.firstChild).toHaveClass(cls)
    expect(container).toHaveTextContent(text)
  })

  it('MethodBadge colours by method and can shorten DELETE', () => {
    const { container } = render(<><MethodBadge method="GET" /><MethodBadge method="DELETE" short /></>)
    const [get, del] = container.querySelectorAll('.m')
    expect(get).toHaveClass('m-GET')
    expect(get).toHaveTextContent('GET')
    expect(del).toHaveClass('m-DELETE')
    expect(del).toHaveTextContent('DEL')
    expect(del).toHaveAttribute('aria-label', 'DELETE')
  })

  it('Tag marks AI-sourced items', () => {
    const { container } = render(<><Tag>Manual</Tag><Tag ai>AI</Tag></>)
    const [manual, ai] = container.querySelectorAll('.tag')
    expect(manual).not.toHaveClass('src-ai')
    expect(ai).toHaveClass('src-ai')
  })
})

describe('Card', () => {
  it('renders a titled section with subtitle, actions and padded body', () => {
    render(<Card title="Slowest endpoints" subtitle="p95" actions={<button>View all</button>}>body</Card>)
    const section = screen.getByRole('region', { name: 'Slowest endpoints' })
    expect(section).toHaveClass('card')
    expect(screen.getByRole('heading', { level: 2, name: 'Slowest endpoints' })).toBeInTheDocument()
    expect(screen.getByText('p95')).toHaveClass('sub')
    expect(screen.getByText('body')).toHaveClass('card-body')
  })

  it('can run edge to edge without a header or padding', () => {
    const { container } = render(<Card padded={false}><table /></Card>)
    expect(container.querySelector('.card-head')).toBeNull()
    expect(container.querySelector('.card-body')).toBeNull()
  })
})

describe('toggles', () => {
  it('Checkbox and Switch report the new checked value', async () => {
    const user = userEvent.setup()
    const onCheck = vi.fn()
    const onSwitch = vi.fn()
    render(<><Checkbox aria-label="Select all" checked={false} onChange={onCheck} /><Switch aria-label="Send bodies" checked onChange={onSwitch} /></>)
    await user.click(screen.getByRole('checkbox', { name: 'Select all' }))
    expect(onCheck).toHaveBeenCalledWith(true)
    const sw = screen.getByRole('switch', { name: 'Send bodies' })
    expect(sw).toHaveClass('switch')
    await user.click(sw)
    expect(onSwitch).toHaveBeenCalledWith(false)
  })

  it('SegmentedControl presses exactly one option', async () => {
    const user = userEvent.setup()
    const onChange = vi.fn()
    render(<SegmentedControl label="Range" value="7d" onChange={onChange} options={[{ value: '24h', label: '24h' }, { value: '7d', label: '7d' }]} />)
    expect(screen.getByRole('group', { name: 'Range' })).toHaveClass('seg')
    expect(screen.getByRole('button', { name: '7d' })).toHaveAttribute('aria-pressed', 'true')
    expect(screen.getByRole('button', { name: '24h' })).toHaveAttribute('aria-pressed', 'false')
    await user.click(screen.getByRole('button', { name: '24h' }))
    expect(onChange).toHaveBeenCalledWith('24h')
  })

  it('Chip is pressable for filters and plain for suggestions', () => {
    render(<><Chip pressed onClick={() => {}}>Failed</Chip><Chip onClick={() => {}}>Suggest</Chip></>)
    expect(screen.getByRole('button', { name: 'Failed' })).toHaveAttribute('aria-pressed', 'true')
    expect(screen.getByRole('button', { name: 'Suggest' })).not.toHaveAttribute('aria-pressed')
  })
})

describe('loading and empty states', () => {
  it('Skeleton announces loading and draws one line per width', () => {
    const { container } = render(<Skeleton widths={[50, 30]} />)
    expect(screen.getByRole('status')).toHaveTextContent('Loading…')
    const lines = container.querySelectorAll('.skeleton')
    expect(lines).toHaveLength(2)
    expect(lines[0]).toHaveStyle({ width: '50%' })
  })

  it.each([
    ['card', 'card empty'],
    ['plain', 'empty'],
  ] as const)('EmptyState %s variant uses "%s"', (variant, cls) => {
    const { container } = render(<EmptyState variant={variant} illustration="x.svg" title="Nothing here">Try again.</EmptyState>)
    expect(container.firstChild).toHaveClass(...cls.split(' '))
    expect(screen.getByRole('heading', { level: 3, name: 'Nothing here' })).toBeInTheDocument()
    expect(container.querySelector('img')).toHaveAttribute('alt', '')
  })

  it('EmptyState pane variant centres in a workspace pane and shows its action', () => {
    const { container } = render(<EmptyState variant="pane" illustration="x.svg" title="No response yet" action={<button>Send</button>} />)
    expect(container.firstChild).toHaveClass('resp-empty')
    expect(screen.getByRole('button', { name: 'Send' })).toBeInTheDocument()
  })
})

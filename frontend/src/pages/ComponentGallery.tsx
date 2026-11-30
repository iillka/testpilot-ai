import { useState } from 'react'
import emptySearch from '../assets/illustrations/empty-search.svg'
import errorConnection from '../assets/illustrations/error-connection.svg'
import { Button, ButtonLink } from '../components/ui/Button'
import { Card } from '../components/ui/Card'
import { Checkbox } from '../components/ui/Checkbox'
import { Chip } from '../components/ui/Chip'
import { CodeEditor } from '../components/ui/CodeEditor'
import { CodeViewer } from '../components/ui/CodeViewer'
import { EmptyState } from '../components/ui/EmptyState'
import { Field } from '../components/ui/Field'
import { Input } from '../components/ui/Input'
import { KeyValueEditor, type KeyValueRow } from '../components/ui/KeyValueEditor'
import { MethodBadge } from '../components/ui/MethodBadge'
import { Pill, StatusPill } from '../components/ui/Pill'
import { SegmentedControl } from '../components/ui/SegmentedControl'
import { Select } from '../components/ui/Select'
import { Skeleton } from '../components/ui/Skeleton'
import { Switch } from '../components/ui/Switch'
import { TabPanel, Tabs } from '../components/ui/Tabs'
import { Tag } from '../components/ui/Tag'
import { useTheme, type ThemePreference } from '../hooks/useTheme'
import { useToast } from '../hooks/useToast'
import { HTTP_METHODS } from '../lib/http'


const SAMPLE_JSON = { id: 42, email: 'user@example.com', active: true, manager: null, teams: [{ id: 't1', name: 'platform' }], tags: [] }

export function ComponentGallery() {
  const { preference, setPreference } = useTheme()
  const toast = useToast()
  const [tab, setTab] = useState<'params' | 'headers' | 'body'>('headers')
  const [headers, setHeaders] = useState<KeyValueRow[]>([
    { id: 'h1', enabled: true, key: 'Accept', value: 'application/json' },
    { id: 'h2', enabled: false, key: 'X-Debug', value: '1' },
  ])
  const [body, setBody] = useState('{\n  "name": "Example"\n}')
  const [method, setMethod] = useState('GET')
  const [checked, setChecked] = useState(true)
  const [on, setOn] = useState(true)
  const [chip, setChip] = useState('all')
  const [loading, setLoading] = useState(false)

  return (
    <div className="content" style={{ height: '100vh' }}>
      <div className="page">
        <div className="page-head">
          <div><h1>Component gallery</h1><p>Development only · synthetic data</p></div>
          <div className="actions">
            <SegmentedControl<ThemePreference> label="Theme" value={preference} onChange={setPreference}
              options={[{ value: 'light', label: 'Light' }, { value: 'dark', label: 'Dark' }, { value: 'system', label: 'System' }]} />
            <ButtonLink to="/dashboard" variant="primary" icon="dashboard">Back to app</ButtonLink>
          </div>
        </div>

        <div className="stack" style={{ gap: 16 }}>
          <Card title="Buttons" subtitle="default · primary · ai · ghost · small · icon-only · loading">
            <div className="row" style={{ flexWrap: 'wrap' }}>
              <Button icon="plus">Add test</Button>
              <Button variant="primary" icon="send">Send</Button>
              <Button variant="ai" icon="ai-pulse">Generate tests</Button>
              <Button variant="ghost" icon="trash">Clear</Button>
              <Button size="sm" icon="edit">Edit</Button>
              <Button variant="ghost" icon="copy" tooltip="Copy response" aria-label="Copy response" />
              <Button variant="primary" icon="send" loading={loading} onClick={() => { setLoading(true); window.setTimeout(() => setLoading(false), 1500) }}>
                {loading ? 'Sending…' : 'Try loading'}
              </Button>
              <Button disabled>Disabled</Button>
            </div>
          </Card>

          <Card title="Status" subtitle="pills · tags · methods">
            <div className="stack">
              <div className="row" style={{ flexWrap: 'wrap' }}>
                <Pill tone="pass">passed</Pill><Pill tone="fail">failed</Pill><Pill tone="warn">slow</Pill>
                <Pill tone="info">redirect</Pill><Pill tone="ai">AI</Pill><Pill tone="neutral" dot={false}>pending</Pill>
              </div>
              <div className="row" style={{ flexWrap: 'wrap' }}>
                {[200, 201, 304, 404, 422, 500, 599].map((s) => <StatusPill key={s} status={s} />)}
              </div>
              <div className="row" style={{ flexWrap: 'wrap' }}>
                <Tag>Negative</Tag><Tag ai>AI</Tag><Tag>Manual</Tag>
                {HTTP_METHODS.map((m) => <MethodBadge key={m} method={m} />)}
                <MethodBadge method="DELETE" short />
              </div>
            </div>
          </Card>

          <Card title="Form controls">
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(240px, 1fr))', gap: 16 }}>
              <Field label="Base URL" hint="Only APIs you are authorised to test.">
                {({ id, describedBy }) => <Input id={id} aria-describedby={describedBy} mono defaultValue="https://jsonplaceholder.typicode.com" />}
              </Field>
              <Field label="Method">
                {({ id }) => <Select id={id} value={method} onChange={(e) => setMethod(e.target.value)} options={HTTP_METHODS.map((m) => ({ value: m, label: m }))} />}
              </Field>
              <div className="stack">
                <label className="row"><Checkbox checked={checked} onChange={setChecked} /> Select all</label>
                <label className="row"><Switch checked={on} onChange={setOn} /> Send response bodies to AI</label>
                <div className="row">
                  {['all', 'fail', 'pass'].map((c) => <Chip key={c} pressed={chip === c} onClick={() => setChip(c)}>{c}</Chip>)}
                </div>
              </div>
            </div>
          </Card>

          <Card title="Tabs, key-value editor, code" padded={false}>
            <Tabs label="Request" idPrefix="gallery-req" value={tab} onChange={setTab}
              tabs={[{ id: 'params', label: 'Params' }, { id: 'headers', label: 'Headers', count: headers.filter((h) => h.enabled).length }, { id: 'body', label: 'Body' }]}>
              <StatusPill status={200} />
            </Tabs>
            <TabPanel idPrefix="gallery-req" value={tab}>
              {tab === 'headers' && <KeyValueEditor itemLabel="Header" rows={headers} onChange={setHeaders} />}
              {tab === 'params' && <KeyValueEditor itemLabel="Query parameter" rows={[]} onChange={() => {}} withDescription />}
              {tab === 'body' && <CodeEditor label="JSON body" value={body} onChange={setBody} />}
            </TabPanel>
            <CodeViewer label="Response body" json={SAMPLE_JSON} />
          </Card>

          <Card title="Feedback" subtitle="toast · skeleton · empty states">
            <div className="stack">
              <div className="row" style={{ flexWrap: 'wrap' }}>
                <Button size="sm" onClick={() => toast('Response copied to clipboard')}>Success toast</Button>
                <Button size="sm" onClick={() => toast('Select at least one test to run', 'fail')}>Error toast</Button>
                <Button size="sm" variant="ai" icon="ai-pulse" onClick={() => toast('Tests generated · review before running', 'ai')}>AI toast</Button>
              </div>
              <Skeleton />
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))', gap: 16 }}>
                <EmptyState variant="card" illustration={emptySearch} title="No requests match" action={<Button>Clear filters</Button>}>
                  Try a different search or clear the filters.
                </EmptyState>
                <div className="card" style={{ height: 320 }}>
                  <EmptyState variant="pane" illustration={errorConnection} title="Could not reach the API">
                    The connection was refused. Check the URL.
                  </EmptyState>
                </div>
              </div>
            </div>
          </Card>
        </div>
      </div>
    </div>
  )
}

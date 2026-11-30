import { useState } from 'react'
import emptyRequests from '../../assets/illustrations/empty-requests.svg'
import errorConnection from '../../assets/illustrations/error-connection.svg'
import { formatBytes } from '../../lib/format'
import type { ApiResponse } from '../../types/api'
import { Button } from '../ui/Button'
import { CodeViewer } from '../ui/CodeViewer'
import { EmptyState } from '../ui/EmptyState'
import { StatusPill } from '../ui/Pill'
import { Skeleton } from '../ui/Skeleton'
import { TabPanel, Tabs } from '../ui/Tabs'

export type ResponsePhase = 'idle' | 'loading' | 'done' | 'error'
type ResponseTab = 'body' | 'headers' | 'timing'

export interface ResponseError {
  code: string
  message: string
}

interface ResponsePaneProps {
  phase: ResponsePhase
  response: ApiResponse | null
  host: string
  error?: ResponseError | null
  onCopy: () => void
  onDiagnose: () => void
}

function PulseLine() {
  return (
    <svg className="pulse-line" viewBox="0 0 48 20" fill="none" aria-hidden="true">
      <path d="M2 11h8l5-8 7 14 5-9 4 3h15" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  )
}

function SizeLabel({ bytes }: { bytes: number }) {
  const [amount, unit] = formatBytes(bytes).split(' ')
  return <span className="hide-sm"><b>{amount}</b> {unit}</span>
}

function errorTitle(error: ResponseError | null | undefined, host: string): string {
  if (error?.code === 'backend_unreachable') return 'TestPilot backend not reachable'
  if (error && ['url_blocked', 'redirect_blocked'].includes(error.code)) return 'Request blocked'
  if (error && ['invalid_url', 'invalid_json_body', 'validation_error', 'payload_too_large'].includes(error.code)) return 'Request not sent'
  if (error && ['rate_limited', 'too_many_concurrent'].includes(error.code)) return 'Too many requests'
  return `Could not reach ${host}`
}

export function ResponsePane({ phase, response, host, error, onCopy, onDiagnose }: ResponsePaneProps) {
  const [tab, setTab] = useState<ResponseTab>('body')

  if (phase === 'idle') {
    return (
      <section className="pane" aria-label="Response">
        <EmptyState variant="pane" illustration={emptyRequests} title="No response yet">
          Send the request to see the response here.<br /><kbd>⌘</kbd> <kbd>↵</kbd> to send
        </EmptyState>
      </section>
    )
  }

  if (phase === 'loading') {
    return (
      <section className="pane" aria-label="Response">
        <div className="tabs"><span className="resp-meta"><PulseLine /><span>Sending…</span></span></div>
        <div className="pane-body"><Skeleton label="Sending request…" /></div>
      </section>
    )
  }

  if (phase === 'error' || !response) {
    return (
      <section className="pane" aria-label="Response">
        <EmptyState variant="pane" illustration={errorConnection} title={errorTitle(error, host)}
          action={<Button variant="ai" icon="ai-pulse" onClick={onDiagnose}>Diagnose with AI</Button>}>
          {error?.message ?? 'The connection failed. Check the URL and that the API is running.'}
        </EmptyState>
      </section>
    )
  }

  return (
    <section className="pane" aria-label="Response">
      <Tabs label="Response" idPrefix="resp" value={tab} onChange={setTab}
        tabs={[{ id: 'body', label: 'Body' }, { id: 'headers', label: 'Headers' }, { id: 'timing', label: 'Timing' }]}>
        <span className="resp-meta">
          <StatusPill status={response.status} />
          <span className="hide-sm"><b>{response.timeMs}</b> ms</span>
          <SizeLabel bytes={response.sizeBytes} />
          <Button variant="ghost" size="sm" icon="copy" tooltip="Copy response" aria-label="Copy response" onClick={onCopy} />
        </span>
      </Tabs>
      <TabPanel idPrefix="resp" value={tab} className="pane-body">
        {tab === 'body' && <CodeViewer label="Response body" json={response.body} text={response.bodyText} />}
        {tab === 'headers' && (
          <table className="kv hdr-table">
            <tbody>{response.headers.map(([k, v]) => <tr key={k}><td>{k}</td><td>{v}</td></tr>)}</tbody>
          </table>
        )}
        {tab === 'timing' && (
          <div className="timing">
            <div className="timing-row"><b>Total</b><span /><b style={{ textAlign: 'right' }}>{response.timeMs} ms</b></div>
            <p className="muted" style={{ fontSize: 12, marginTop: 6 }}>From sending the request to receiving the last byte of the response.</p>
          </div>
        )}
      </TabPanel>
    </section>
  )
}

import { useEffect, useRef, useState } from 'react'
import { useLocation, useNavigate } from 'react-router'
import { Icon } from '../components/Icon'
import { Button } from '../components/ui/Button'
import { CodeEditor } from '../components/ui/CodeEditor'
import { KeyValueEditor, newRowId } from '../components/ui/KeyValueEditor'
import { TabPanel, Tabs } from '../components/ui/Tabs'
import { AuthSettings, EMPTY_AUTH, type AuthValues } from '../components/workspace/AuthSettings'
import { ResponsePane, type ResponseError, type ResponsePhase } from '../components/workspace/ResponsePane'
import { ApiError, errorMessage } from '../api/client'
import { executeRequest, generateTests, getHistoryEntry, getSettings } from '../api/endpoints'
import { apiResponseIn, draftFromHistory, executeRequestOut, missingAuth, responseFromHistory } from '../api/mappers'
import { useAssistant } from '../hooks/useAssistant'
import { useToast } from '../hooks/useToast'
import { HTTP_METHODS, isWriteMethod, statusText, type HttpMethod } from '../lib/http'
import { PREF_KEYS, readPreference, writePreference } from '../lib/storage'
import { buildUrl, hostOf, isHttpUrl, paramsFromUrl } from '../lib/url'
import type { ApiResponse, KeyValue, RequestDraft } from '../types/api'

type RequestTab = 'params' | 'headers' | 'body' | 'auth'
type Layout = 'stack' | 'side'

export interface WorkspaceLocationState {
  historyId?: number
  method?: HttpMethod
  url?: string
}

const BLANK_REQUEST: RequestDraft = { method: 'GET', url: '', params: [], headers: [], body: '', authType: 'none' }

function initialDraft(state: WorkspaceLocationState | null): RequestDraft {
  if (!state?.url) return BLANK_REQUEST
  const { base, params } = paramsFromUrl(state.url, [], newRowId)
  return { ...BLANK_REQUEST, method: state.method ?? 'GET', url: base, params }
}

function confirmWrite(method: HttpMethod, url: string): boolean {
  return window.confirm(`Send this ${method} request to ${url}? ${method} requests can create, change or delete data. `
    + 'Only send it to an API you own or are authorised to test.')
}

function tabTitle(url: string): string {
  if (!url) return 'Untitled request'
  try { return new URL(url).pathname } catch { return url }
}

export function WorkspacePage() {
  const location = useLocation()
  const navigate = useNavigate()
  const toast = useToast()
  const { ask } = useAssistant()
  const state = location.state as WorkspaceLocationState | null

  const [draft, setDraft] = useState<RequestDraft>(() => initialDraft(state))
  const [auth, setAuth] = useState<AuthValues>(EMPTY_AUTH)
  const [tab, setTab] = useState<RequestTab>('params')
  const [layout, setLayout] = useState<Layout>(() => (readPreference(PREF_KEYS.layout, 'stack') === 'side' ? 'side' : 'stack'))
  const [phase, setPhase] = useState<ResponsePhase>(state?.historyId ? 'loading' : 'idle')
  const [response, setResponse] = useState<ApiResponse | null>(null)
  const [error, setError] = useState<ResponseError | null>(null)
  const [historyId, setHistoryId] = useState<number | null>(state?.historyId ?? null)
  const [generating, setGenerating] = useState(false)
  const [typedUrl, setTypedUrl] = useState<string | null>(null)
  const sendSeq = useRef(0)
  const [defaultHeaders, setDefaultHeaders] = useState<KeyValue[]>([])

  const fullUrl = buildUrl(draft.url, draft.params)
  const update = (patch: Partial<RequestDraft>) => {
    setDraft((d) => ({ ...d, ...patch }))
    setHistoryId(null)
  }

  useEffect(() => {
    let active = true
    getSettings()
      .then((settings) => {
        if (!active) return
        const rows = settings.default_headers.map((h) => ({ id: newRowId(), ...h }))
        setDefaultHeaders(rows)
        if (!state?.historyId && !state?.url) setDraft((d) => (d.url || d.headers.length ? d : { ...d, headers: rows.map((r) => ({ ...r, id: newRowId() })) }))
      })
      .catch(() => {  })
    return () => { active = false }
  }, [])

  useEffect(() => {
    const id = state?.historyId
    if (!id) return
    let active = true
    getHistoryEntry(id)
      .then((detail) => {
        if (!active) return
        const { draft: loaded, redacted } = draftFromHistory(detail)
        const saved = responseFromHistory(detail)
        setDraft(loaded)
        setResponse(saved)
        setError(saved ? null : { code: detail.response?.error_code ?? 'no_response', message: detail.response?.error_message ?? 'No response was saved for this request.' })
        setPhase(saved ? 'done' : 'error')
        if (redacted) toast(`${redacted} secret value${redacted === 1 ? ' was' : 's were'} not saved. Re-enter ${redacted === 1 ? 'it' : 'them'} before sending.`, 'info')
      })
      .catch((e: unknown) => {
        if (!active) return
        setPhase('error')
        setError({ code: e instanceof ApiError ? e.code : 'error', message: errorMessage(e) })
      })
    return () => { active = false }
  }, [state?.historyId, toast])

  async function send() {
    if (!isHttpUrl(fullUrl)) {
      toast('Enter a full URL starting with http:// or https://', 'fail')
      return
    }
    const authProblem = missingAuth(draft.authType, auth)
    if (authProblem) {
      toast(authProblem, 'fail')
      return
    }
    const write = isWriteMethod(draft.method)
    if (write && !confirmWrite(draft.method, fullUrl)) return

    const seq = ++sendSeq.current
    setPhase('loading')
    try {
      const out = await executeRequest(executeRequestOut(draft, auth, write))
      if (seq !== sendSeq.current) return
      setHistoryId(out.history_id)
      const answer = apiResponseIn(out)
      setResponse(answer)
      if (answer) {
        setError(null)
        setPhase('done')
        toast(`${answer.status} ${statusText(answer.status)} · ${answer.timeMs} ms`.replace('  ', ' '))
      } else {
        setError(out.error ?? { code: 'no_response', message: 'No response arrived.' })
        setPhase('error')
      }
    } catch (e) {
      if (seq !== sendSeq.current) return
      setResponse(null)
      setError({ code: e instanceof ApiError ? e.code : 'error', message: errorMessage(e) })
      setPhase('error')
    }
  }

  useEffect(() => {
    function onKeyDown(event: KeyboardEvent) {
      if ((event.metaKey || event.ctrlKey) && event.key === 'Enter') {
        event.preventDefault()
        send()
      }
    }
    document.addEventListener('keydown', onKeyDown)
    return () => document.removeEventListener('keydown', onKeyDown)
  })

  function newRequest() {
    sendSeq.current += 1
    setDraft({ ...BLANK_REQUEST, headers: defaultHeaders.map((r) => ({ ...r, id: newRowId() })) })
    setAuth(EMPTY_AUTH)
    setResponse(null)
    setError(null)
    setHistoryId(null)
    setPhase('idle')
    setTab('params')
  }

  async function proposeTests() {
    if (historyId === null) {
      toast('Send the request first: tests are generated from a saved request and its response.', 'info')
      return
    }
    setGenerating(true)
    try {
      const out = await generateTests(historyId)
      const n = out.created.length
      const label = out.is_mock ? ' (mock AI)' : ''
      if (n === 0) {
        toast(`No new tests${label}: ${out.duplicates} already existed, ${out.discarded} were invalid.`, 'info')
      } else {
        toast(`${n} test${n === 1 ? '' : 's'} proposed${label} · review before running`, 'ai')
      }
      navigate(`/results?request=${historyId}`)
    } catch (e) {
      toast(errorMessage(e), 'fail')
    } finally {
      setGenerating(false)
    }
  }

  async function copyResponse() {
    if (!response) return
    const text = response.body !== undefined ? JSON.stringify(response.body, null, 2) : response.bodyText ?? ''
    try {
      await navigator.clipboard.writeText(text)
      toast('Response copied to clipboard')
    } catch {
      toast('Could not copy: the browser blocked clipboard access', 'fail')
    }
  }

  function toggleLayout() {
    const next: Layout = layout === 'stack' ? 'side' : 'stack'
    setLayout(next)
    writePreference(PREF_KEYS.layout, next)
  }

  const enabledParams = draft.params.filter((p) => p.enabled).length

  return (
    <div className="ws">
      <div className="req-tabs" role="group" aria-label="Open request">
        <span className="req-tab active">
          <span className={`m m-${draft.method}`}>{draft.method}</span>
          <span className="mono">{tabTitle(draft.url)}</span>
          <button type="button" aria-label="Close request" onClick={newRequest} style={{ border: 0, background: 'none', padding: 0, display: 'inline-flex', color: 'inherit' }}>
            <Icon name="x-circle" className="icon icon-sm x" />
          </button>
        </span>
        <button className="req-tab" type="button" aria-label="New request" style={{ border: 0, background: 'none' }} onClick={newRequest}>
          <Icon name="plus" className="icon icon-sm" />
        </button>
      </div>

      <div className="urlbar">
        <div className="url-field">
          <label className="method-select">
            <span className="sr-only">HTTP method</span>
            <select className={`m-${draft.method}`} value={draft.method} onChange={(e) => update({ method: e.target.value as HttpMethod })}>
              {HTTP_METHODS.map((m) => <option key={m}>{m}</option>)}
            </select>
            <Icon name="chevron-down" className="icon icon-sm" />
          </label>
          <label className="sr-only" htmlFor="urlInput">Request URL</label>
          <input
            id="urlInput"
            className="url-input"
            spellCheck={false}
            placeholder="https://api.example.com/v1/users"
            value={typedUrl ?? fullUrl}
            onFocus={() => setTypedUrl(fullUrl)}
            onBlur={() => setTypedUrl(null)}
            onChange={(e) => {
              setTypedUrl(e.target.value)
              const { base, params } = paramsFromUrl(e.target.value, draft.params, newRowId)
              update({ url: base, params })
            }}
            onKeyDown={(e) => { if (e.key === 'Enter' && !e.metaKey && !e.ctrlKey) send() }}
          />
        </div>
        <Button variant="ai" icon="ai-pulse" disabled={generating} onClick={proposeTests}>
          {generating ? 'Generating…' : 'Generate tests'}
        </Button>
        <Button variant="primary" icon="send" loading={phase === 'loading'} onClick={send}>Send</Button>
      </div>

      <div className={layout === 'side' ? 'ws-split side' : 'ws-split'}>
        <section className="pane" aria-label="Request">
          <Tabs label="Request" idPrefix="req" value={tab} onChange={setTab}
            tabs={[
              { id: 'params', label: 'Params', count: enabledParams },
              { id: 'headers', label: 'Headers', count: draft.headers.length },
              { id: 'body', label: 'Body' },
              { id: 'auth', label: 'Authorization' },
            ]}>
            <Button variant="ghost" size="sm" icon="command" className="hide-sm"
              tooltip={layout === 'stack' ? 'Side by side' : 'Stacked'} onClick={toggleLayout}>Layout</Button>
          </Tabs>
          <TabPanel idPrefix="req" value={tab} className="pane-body">
            {tab === 'params' && <KeyValueEditor itemLabel="Query parameter" withDescription rows={draft.params} onChange={(params) => update({ params })} />}
            {tab === 'headers' && <KeyValueEditor itemLabel="Header" rows={draft.headers} onChange={(headers) => update({ headers })} />}
            {tab === 'body' && <CodeEditor label="JSON body" value={draft.body} onChange={(body) => update({ body })} />}
            {tab === 'auth' && <AuthSettings type={draft.authType} values={auth} onTypeChange={(authType) => update({ authType })} onChange={setAuth} />}
          </TabPanel>
        </section>
        <div className="resizer" role="separator" aria-orientation={layout === 'side' ? 'vertical' : 'horizontal'} aria-label="Resize panes" />
        <ResponsePane phase={phase} response={response} host={hostOf(fullUrl)} error={error} onCopy={copyResponse}
          onDiagnose={() => ask("Why can't I connect?")} />
      </div>
    </div>
  )
}

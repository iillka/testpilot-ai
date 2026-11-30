import { useCallback, useEffect, useRef, useState, type MouseEvent, type ReactNode } from 'react'
import { errorMessage } from '../api/client'
import { getAiStatus, getSettings, updateSettings } from '../api/endpoints'
import type { AIStatusOut, SettingsOut, SettingsUpdateIn } from '../api/types'
import { newRowId } from '../components/ui/KeyValueEditor'
import { Button } from '../components/ui/Button'
import { Card } from '../components/ui/Card'
import { Input } from '../components/ui/Input'
import { KeyValueEditor } from '../components/ui/KeyValueEditor'
import { Pill } from '../components/ui/Pill'
import { SegmentedControl } from '../components/ui/SegmentedControl'
import { Select } from '../components/ui/Select'
import { Skeleton } from '../components/ui/Skeleton'
import { Switch } from '../components/ui/Switch'
import { useTheme, type ThemePreference } from '../hooks/useTheme'
import { useToast } from '../hooks/useToast'
import { readDensity, readReduceMotion, setDensity, setReduceMotion, type Density } from '../lib/preferences'
import { PREF_KEYS, readPreference, writePreference } from '../lib/storage'
import type { KeyValue } from '../types/api'

type Provider = 'gemini' | 'openai_compatible' | 'mock'
type Save = 'idle' | 'saving' | 'saved' | 'error'

export const SETTINGS_SAVE_DELAY_MS = 500
const DEFAULT_MODEL = 'gemini-3.5-flash-lite'

const AI_STATE_PILL: Record<AIStatusOut['state'], { tone: 'pass' | 'fail' | 'warn' | 'neutral'; label: string } | null> = {
  ready: { tone: 'pass', label: 'Connected' },
  unknown: null,
  mock: null,
  not_configured: { tone: 'fail', label: 'Not configured' },
  rate_limited: { tone: 'warn', label: 'Rate limited' },
  quota_exhausted: { tone: 'warn', label: 'Daily quota used up' },
  timeout: { tone: 'warn', label: 'No answer in time' },
  invalid_output: { tone: 'warn', label: 'Invalid answer' },
  unavailable: { tone: 'fail', label: 'Unavailable' },
}

const SAVE_TEXT: Record<Save, string> = { idle: '', saving: ' · saving…', saved: ' · saved', error: ' · not saved' }

const SECTIONS = [
  { id: 's-ai', label: 'AI provider' },
  { id: 's-api', label: 'Request defaults' },
  { id: 's-appearance', label: 'Appearance' },
  { id: 's-keys', label: 'Shortcuts' },
]

function SettingRow({ title, description, children }: { title: string; description?: ReactNode; children: ReactNode }) {
  return (
    <div className="set-row">
      <div><h3>{title}</h3>{description && <p>{description}</p>}</div>
      <div>{children}</div>
    </div>
  )
}

function ThemePreview({ bg, side, line, accent }: { bg: string; side: string; line: string; accent: string }) {
  return (
    <div className="theme-prev" style={{ background: bg }} aria-hidden="true">
      <div className="s" style={{ background: side }} />
      <div className="c">
        <i style={{ background: line, width: '70%' }} /><i style={{ background: line, width: '45%' }} /><i style={{ background: accent, width: '30%' }} />
      </div>
    </div>
  )
}

export function SettingsPage() {
  const toast = useToast()
  const { preference, setPreference } = useTheme()
  const [server, setServer] = useState<SettingsOut | null>(null)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [reloads, setReloads] = useState(0)
  const [save, setSave] = useState<Save>('idle')
  const [ai, setAi] = useState<AIStatusOut | null>(null)
  const [checking, setChecking] = useState(false)
  const [temperature, setTemperature] = useState(0.2)
  const [timeoutMs, setTimeoutMs] = useState('15000')
  const [defaultHeaders, setDefaultHeaders] = useState<KeyValue[]>([])
  const [density, setDensityState] = useState<Density>(readDensity)
  const [layout, setLayout] = useState<'stack' | 'side'>(() => (readPreference(PREF_KEYS.layout, 'stack') === 'side' ? 'side' : 'stack'))
  const [reduceMotion, setReduceMotionState] = useState(readReduceMotion)
  const [activeSection, setActiveSection] = useState(SECTIONS[0].id)
  const saveTimer = useRef<number | undefined>(undefined)
  const pending = useRef<SettingsUpdateIn>({})

  const reload = useCallback(() => setReloads((n) => n + 1), [])

  const show = useCallback((out: SettingsOut) => {
    setServer(out)
    setTemperature(out.ai_temperature)
    setTimeoutMs(String(out.request_timeout_ms))
    setDefaultHeaders(out.default_headers.map((h) => ({ id: newRowId(), ...h })))
  }, [])

  useEffect(() => {
    let active = true
    setLoadError(null)
    Promise.all([getSettings(), getAiStatus()])
      .then(([settings, status]) => { if (active) { show(settings); setAi(status) } })
      .catch((e: unknown) => { if (active) setLoadError(errorMessage(e)) })
    return () => { active = false }
  }, [reloads, show])

  useEffect(() => () => window.clearTimeout(saveTimer.current), [])

  const persist = useCallback((change: SettingsUpdateIn, delayMs = 0) => {
    pending.current = { ...pending.current, ...change }
    window.clearTimeout(saveTimer.current)
    setSave('saving')
    saveTimer.current = window.setTimeout(async () => {
      const body = pending.current
      pending.current = {}
      try {
        const out = await updateSettings(body)
        setServer(out)
        setSave('saved')
        if ('ai_provider' in body || 'gemini_model' in body) setAi(await getAiStatus())
      } catch (e) {
        setSave('error')
        toast(errorMessage(e), 'fail')
        reload()
      }
    }, delayMs)
  }, [reload, toast])

  async function testConnection() {
    setChecking(true)
    try {
      setAi(await getAiStatus(true))
    } catch (e) {
      toast(errorMessage(e), 'fail')
    } finally {
      setChecking(false)
    }
  }

  function jumpTo(event: MouseEvent<HTMLAnchorElement>, id: string) {
    event.preventDefault()
    document.getElementById(id)?.scrollIntoView?.({ behavior: 'smooth', block: 'start' })
    setActiveSection(id)
  }

  const timeoutValid = /^\d+$/.test(timeoutMs) && Number(timeoutMs) >= 1000 && Number(timeoutMs) <= 60000
  const provider: Provider = server?.ai_provider ?? 'gemini'
  const pill = ai ? AI_STATE_PILL[ai.state] : null
  const configured = provider === 'openai_compatible' ? Boolean(server?.compatible_configured) : Boolean(server?.key_configured)
  const models = (server?.gemini_models ?? [DEFAULT_MODEL]).map((m) => ({ value: m, label: m === DEFAULT_MODEL ? `${m} (default)` : m }))

  return (
    <div className="page">
      <div className="page-head">
        <div><h1>Settings</h1><p>This computer · local user{SAVE_TEXT[save]}</p></div>
      </div>
      <div className="settings">
        <nav className="settings-nav" aria-label="Settings sections">
          {SECTIONS.map((s) => (
            <a key={s.id} href={`#${s.id}`} className={activeSection === s.id ? 'on' : undefined}
              aria-current={activeSection === s.id ? 'true' : undefined} onClick={(e) => jumpTo(e, s.id)}>{s.label}</a>
          ))}
        </nav>

        <div>
          <section className="section" id="s-ai" aria-labelledby="s-ai-title">
            <h2 id="s-ai-title">AI provider</h2>
            <p>Used for test generation and failure analysis. Secrets and personal data are always removed before anything is sent.</p>
            {!server ? (
              <Card>{loadError ? (
                <div className="stack">
                  <span style={{ color: 'var(--fail)' }}>Could not load settings: {loadError}</span>
                  <div><Button size="sm" onClick={reload}>Try again</Button></div>
                </div>
              ) : <Skeleton label="Loading settings…" />}</Card>
            ) : (
            <Card padded={false}>
              <SettingRow title="Provider" description="Who answers AI requests.">
                <div className="providers" role="radiogroup" aria-label="AI provider">
                  <button type="button" className="provider" role="radio" aria-checked={provider === 'gemini'} onClick={() => persist({ ai_provider: 'gemini' })}>
                    <b>Google Gemini</b><small>Free tier · real AI answers</small>
                  </button>
                  <button type="button" className="provider" role="radio" aria-checked={provider === 'openai_compatible'} onClick={() => persist({ ai_provider: 'openai_compatible' })}>
                    <b>OpenAI-compatible</b><small>OpenAI, Groq, Ollama… · your own server or key</small>
                  </button>
                  <button type="button" className="provider" role="radio" aria-checked={provider === 'mock'} onClick={() => persist({ ai_provider: 'mock' })}>
                    <b>Mock AI</b><small>Offline · canned results, always labelled “mock”</small>
                  </button>
                </div>
              </SettingRow>

              {provider !== 'mock' ? (
                <>
                  {provider === 'gemini' ? (
                    <SettingRow title="Model" description="Flash-Lite is the default. Flash writes better edge cases but uses more of the free quota.">
                      <Select aria-label="Gemini model" value={server.gemini_model} onChange={(e) => persist({ gemini_model: e.target.value })} options={models} />
                    </SettingRow>
                  ) : (
                    <SettingRow title="Model" description="Set on the server with OPENAI_COMPAT_MODEL and OPENAI_COMPAT_BASE_URL in .env.">
                      {server.compatible_configured ? (
                        <span><span className="mono">{server.compatible_model}</span> <span className="muted">at {server.compatible_server}</span></span>
                      ) : (
                        <span className="muted">Not configured. Add OPENAI_COMPAT_BASE_URL and OPENAI_COMPAT_MODEL to .env, then restart the backend.</span>
                      )}
                    </SettingRow>
                  )}
                  <SettingRow title={provider === 'gemini' ? 'API key' : 'Connection'} description="Kept in the project's .env file on the server. It never reaches the browser.">
                    <div className="stack">
                      {pill ? (
                        <Pill tone={pill.tone}>{pill.label}</Pill>
                      ) : (
                        <span className="muted">{configured ? 'Configured on the server: not checked yet' : 'Not configured'}</span>
                      )}
                      <div className="row">
                        <Button size="sm" icon="globe" loading={checking} disabled={!configured} onClick={testConnection}>Test connection</Button>
                        <span className="conn muted" role="status">
                          {checking ? 'Connecting…' : ai?.message ?? 'Not tested'}
                        </span>
                      </div>
                    </div>
                  </SettingRow>
                  <SettingRow title="Creativity" description="Temperature for generated tests. Lower is more predictable.">
                    <div className="row">
                      <input type="range" className="range grow" min="0" max="1" step="0.1" aria-label="Temperature"
                        value={temperature} onChange={(e) => { setTemperature(Number(e.target.value)); persist({ ai_temperature: Number(e.target.value) }, SETTINGS_SAVE_DELAY_MS) }} />
                      <span className="mono" style={{ width: 28 }}>{temperature.toFixed(1)}</span>
                    </div>
                  </SettingRow>
                  <SettingRow title="Send response bodies to AI"
                    description={`Off: only the status, headers and field names are sent. Even when on, confidential and personal data are never sent${provider === 'gemini' ? ', and free-tier data may be reviewed by Google' : ''}.`}>
                    <Switch aria-label="Send response bodies to AI" checked={server.send_response_bodies} onChange={(on) => persist({ send_response_bodies: on })} />
                  </SettingRow>
                </>
              ) : (
                <SettingRow title="Mock AI" description="Use it to try the app without an AI key. Every result it produces is labelled “mock”, and it never replaces a real AI silently.">
                  <Pill tone="neutral">Mock results only</Pill>
                </SettingRow>
              )}
            </Card>
            )}
          </section>

          <section className="section" id="s-api" aria-labelledby="s-api-title">
            <h2 id="s-api-title">Request defaults</h2>
            <p>Applied to every new request.</p>
            {!server ? (
              <Card>{loadError ? <span className="muted">Not available while settings can't be loaded.</span> : <Skeleton label="Loading settings…" />}</Card>
            ) : (
            <Card padded={false}>
              <SettingRow title="Timeout" description="Abort requests after this long (1,000 – 60,000 ms).">
                <div className="row">
                  <Input mono aria-label="Timeout in milliseconds" inputMode="numeric" style={{ maxWidth: 120 }}
                    aria-invalid={!timeoutValid} value={timeoutMs} onChange={(e) => {
                      setTimeoutMs(e.target.value)
                      const value = e.target.value
                      if (/^\d+$/.test(value) && Number(value) >= 1000 && Number(value) <= 60000) persist({ request_timeout_ms: Number(value) }, SETTINGS_SAVE_DELAY_MS)
                    }} />
                  <span className="muted">ms</span>
                  {!timeoutValid && <span style={{ color: 'var(--fail)', fontSize: 12 }}>Enter 1000–60000</span>}
                </div>
              </SettingRow>
              <SettingRow title="Follow redirects" description="Every redirect is checked against the same security rules as the first request.">
                <Switch aria-label="Follow redirects" checked={server.follow_redirects} onChange={(on) => persist({ follow_redirects: on })} />
              </SettingRow>
              <SettingRow title="Verify SSL certificates" description="Always on: TestPilot never sends requests over unverified HTTPS.">
                <Switch aria-label="Verify SSL certificates" checked disabled onChange={() => {}} />
              </SettingRow>
              <SettingRow title="Default headers" description="Added to every new request in the workspace, where you can still change them. Saved, so never put credentials here.">
                <div className="card" style={{ overflow: 'hidden' }}>
                  <KeyValueEditor itemLabel="Default header" rows={defaultHeaders} onChange={(rows) => {
                    setDefaultHeaders(rows)
                    persist({ default_headers: rows.filter((r) => r.key.trim()).map(({ enabled, key, value }) => ({ enabled, key: key.trim(), value })) }, SETTINGS_SAVE_DELAY_MS)
                  }} />
                </div>
              </SettingRow>
            </Card>
            )}
          </section>

          <section className="section" id="s-appearance" aria-labelledby="s-appearance-title">
            <h2 id="s-appearance-title">Appearance</h2>
            <p>Saved on this device.</p>
            <Card padded={false}>
              <SettingRow title="Theme" description="System follows your OS setting.">
                <div className="themes" role="radiogroup" aria-label="Theme">
                  {([
                    ['light', 'Light', <ThemePreview key="l" bg="#FAF9F7" side="#F3F1ED" line="#E7E3DE" accent="#D12F66" />],
                    ['dark', 'Dark', <ThemePreview key="d" bg="#141312" side="#100F0E" line="#2D2A26" accent="#E5457A" />],
                    ['system', 'System', (
                      <div key="s" className="theme-prev" style={{ background: 'linear-gradient(90deg,#141312 50%,#FAF9F7 50%)' }} aria-hidden="true">
                        <div className="s" style={{ background: '#100F0E' }} /><div className="c" />
                      </div>
                    )],
                  ] as [ThemePreference, string, ReactNode][]).map(([value, label, preview]) => (
                    <button key={value} type="button" className="theme-opt" role="radio" aria-checked={preference === value} onClick={() => setPreference(value)}>
                      {preview}<span>{label}</span>
                    </button>
                  ))}
                </div>
              </SettingRow>
              <SettingRow title="Density" description="Compact fits more rows in tables and lists.">
                <SegmentedControl<Density> label="Density" value={density}
                  onChange={(d) => { setDensity(d); setDensityState(d) }}
                  options={[{ value: 'comfortable', label: 'Comfortable' }, { value: 'compact', label: 'Compact' }]} />
              </SettingRow>
              <SettingRow title="Request layout" description="Where the response appears in the workspace.">
                <SegmentedControl<'stack' | 'side'> label="Request layout" value={layout}
                  onChange={(l) => { setLayout(l); writePreference(PREF_KEYS.layout, l) }}
                  options={[{ value: 'stack', label: 'Stacked' }, { value: 'side', label: 'Side by side' }]} />
              </SettingRow>
              <SettingRow title="Reduce motion" description="Turns off animations. Your OS setting is always respected too.">
                <Switch aria-label="Reduce motion" checked={reduceMotion} onChange={(on) => { setReduceMotion(on); setReduceMotionState(on) }} />
              </SettingRow>
            </Card>
          </section>

          <section className="section" id="s-keys" aria-labelledby="s-keys-title">
            <h2 id="s-keys-title">Keyboard shortcuts</h2>
            <p>On Windows and Linux use Ctrl instead of ⌘.</p>
            <Card padded={false}>
              {([['Command palette', ['⌘', 'K']], ['Send request', ['⌘', '↵']], ['Toggle assistant', ['⌘', 'J']], ['Close dialogs and menus', ['esc']]] as [string, string[]][]).map(([action, keys]) => (
                <div key={action} className="set-row">
                  <h3>{action}</h3>
                  <div>{keys.map((k, i) => <span key={k}>{i > 0 && ' '}<kbd>{k}</kbd></span>)}</div>
                </div>
              ))}
            </Card>
          </section>
        </div>
      </div>
    </div>
  )
}

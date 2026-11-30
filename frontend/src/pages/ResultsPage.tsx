import { useCallback, useEffect, useState } from 'react'
import { useSearchParams } from 'react-router'
import emptyTests from '../assets/illustrations/empty-tests.svg'
import errorConnection from '../assets/illustrations/error-connection.svg'
import { errorMessage } from '../api/client'
import { analyzeResult, approveTest, deleteTest, generateTests, getHistoryEntry, listTests, runTests, updateTest } from '../api/endpoints'
import { analysisIn, testCaseIn } from '../api/mappers'
import type { AssertionRule, TestCaseOut, TestResultOut } from '../api/types'
import { reviewSummary, TestItem } from '../components/results/TestItem'
import { Button } from '../components/ui/Button'
import { Chip } from '../components/ui/Chip'
import { EmptyState } from '../components/ui/EmptyState'
import { Skeleton } from '../components/ui/Skeleton'
import { useToast } from '../hooks/useToast'
import type { FailureAnalysis, TestCase, TestStatus } from '../types/api'

type Filter = 'all' | 'fail' | 'pass' | 'pending'
const FILTER_EMPTY_WORD: Record<Filter, string> = { all: '', fail: 'failing', pass: 'passed', pending: 'pending' }

type Load = { phase: 'loading' } | { phase: 'error'; message: string } | { phase: 'done' }

function confirmApproval(test: TestCase): { confirmWrite: boolean } | null {
  const intro = `Approve test “${test.name}”?\n\nRules:\n${test.assertion}`
  if (!test.review) {
    return window.confirm(`${intro}\n\nIt checks the saved response only: no request is sent.`) ? { confirmWrite: false } : null
  }
  if (!window.confirm(`${intro}\n\nIt sends this request:\n${reviewSummary(test.review)}\n\nOnly approve requests to APIs you own or are authorised to test.`)) {
    return null
  }
  if (test.review.writesData && !window.confirm(`“${test.name}” sends a ${test.review.method} request, which can create, change or delete data. Approve it anyway?`)) {
    return null
  }
  return { confirmWrite: test.review.writesData }
}

function endpointLabel(method: string, url: string): string {
  return `${method} ${url}`
}

export function ResultsPage() {
  const toast = useToast()
  const [params] = useSearchParams()
  const requestId = Number(params.get('request')) || undefined

  const [load, setLoad] = useState<Load>({ phase: 'loading' })
  const [reloads, setReloads] = useState(0)
  const [raw, setRaw] = useState<TestCaseOut[]>([])
  const [endpoint, setEndpoint] = useState<string | null>(null)
  const [results, setResults] = useState<Map<number, TestResultOut>>(new Map())
  const [analyses, setAnalyses] = useState<Map<number, FailureAnalysis>>(new Map())
  const [selected, setSelected] = useState<Set<number>>(new Set())
  const [running, setRunning] = useState<Set<number>>(new Set())
  const [analysing, setAnalysing] = useState<Set<number>>(new Set())
  const [openIds, setOpenIds] = useState<Set<number>>(new Set())
  const [editingId, setEditingId] = useState<number | null>(null)
  const [filter, setFilter] = useState<Filter>('all')
  const [generating, setGenerating] = useState(false)

  const reload = useCallback(() => setReloads((n) => n + 1), [])

  useEffect(() => {
    let active = true
    Promise.all([listTests(requestId), requestId ? getHistoryEntry(requestId).catch(() => null) : Promise.resolve(null)])
      .then(([tests, entry]) => {
        if (!active) return
        const visible = tests.filter((t) => t.status !== 'rejected')
        setRaw(visible)
        setEndpoint(entry ? endpointLabel(entry.request.method, entry.request.url) : null)
        setSelected((current) => (current.size ? current : new Set(visible.filter((t) => t.status === 'approved').map((t) => t.id))))
        setLoad({ phase: 'done' })
      })
      .catch((e: unknown) => { if (active) setLoad({ phase: 'error', message: errorMessage(e) }) })
    return () => { active = false }
  }, [requestId, reloads])

  const resultOf = (t: TestCaseOut) => results.get(t.id) ?? t.last_result ?? undefined
  const tests: TestCase[] = raw.map((t) => {
    const test = testCaseIn(t, resultOf(t), analyses.get(t.id))
    return running.has(t.id) ? { ...test, status: 'running' } : test
  })
  const count = (status: TestStatus) => tests.filter((t) => t.status === status).length
  const passed = count('pass')
  const failed = count('fail')
  const pending = count('pending') + count('running')
  const shown = tests.filter((t) => filter === 'all' || t.status === filter)
  const shownResults = raw.map(resultOf).filter((r) => r !== undefined)
  const durationMs = shownResults.reduce((sum, r) => sum + (r.time_ms ?? 0), 0)
  const aiTests = tests.filter((t) => t.source === 'ai')
  const generatedBy = aiTests.length === 0 ? 'you' : aiTests.some((t) => t.isMock) ? 'mock AI' : 'AI'

  const replace = (out: TestCaseOut) => setRaw((list) => list.map((t) => (t.id === out.id ? out : t)))
  const toggleIn = (set: Set<number>, id: number, on: boolean) => {
    const next = new Set(set)
    if (on) next.add(id); else next.delete(id)
    return next
  }

  async function run(ids: number[]) {
    if (ids.length === 0) {
      toast('Select at least one test to run', 'fail')
      return
    }
    const runnable: number[] = []
    for (const id of ids) {
      const test = tests.find((t) => t.id === id)
      if (!test) continue
      if (test.approval !== 'approved') {
        const answer = confirmApproval(test)
        if (!answer) continue
        try {
          replace(await approveTest(id, answer.confirmWrite))
        } catch (e) {
          toast(errorMessage(e), 'fail')
          continue
        }
      }
      runnable.push(id)
    }
    if (runnable.length === 0) {
      toast('Nothing to run: no test was approved', 'info')
      return
    }
    const writes = tests.filter((t) => runnable.includes(t.id) && t.review?.writesData)
    if (writes.length && !window.confirm(`${writes.length} of these tests send POST/PUT/PATCH/DELETE requests that can change data. Run them?`)) return

    setRunning(new Set(runnable))
    try {
      const run = await runTests({ test_ids: runnable, confirm_writes: writes.length > 0 })
      setResults((map) => {
        const next = new Map(map)
        for (const r of run.results) next.set(r.test_case_id, r)
        return next
      })
      setAnalyses((map) => {
        const next = new Map(map)
        for (const id of runnable) next.delete(id)
        return next
      })
      toast(`${run.total} test${run.total === 1 ? '' : 's'} run · ${run.failed} failed`, run.failed ? 'fail' : 'pass')
    } catch (e) {
      toast(errorMessage(e), 'fail')
    } finally {
      setRunning(new Set())
    }
  }

  async function save(test: TestCase, rulesJson: string) {
    let rules: unknown
    try {
      rules = JSON.parse(rulesJson)
    } catch {
      toast('The rules must be valid JSON: a list such as [{"type": "status_code", "expected": 200}]', 'fail')
      return
    }
    if (!Array.isArray(rules) || rules.length === 0) {
      toast('The rules must be a non-empty JSON list.', 'fail')
      return
    }
    try {
      const out = await updateTest(test.id, { assertions: rules as AssertionRule[] })
      replace(out)
      setEditingId(null)
      setResults((map) => { const next = new Map(map); next.delete(test.id); return next })
      toast(out.status === 'pending' ? 'Test updated · approve it again before it runs' : 'Test updated')
    } catch (e) {
      toast(errorMessage(e), 'fail')
    }
  }

  async function remove(test: TestCase) {
    if (!window.confirm(`Delete test “${test.name}” and its results? This can't be undone.`)) return
    try {
      await deleteTest(test.id)
      setRaw((list) => list.filter((t) => t.id !== test.id))
      setSelected((s) => toggleIn(s, test.id, false))
      toast('Test removed')
    } catch (e) {
      toast(errorMessage(e), 'fail')
    }
  }

  async function explain(test: TestCase) {
    if (test.resultId === null) return
    setAnalysing((s) => toggleIn(s, test.id, true))
    try {
      const out = await analyzeResult(test.resultId)
      setAnalyses((map) => new Map(map).set(test.id, analysisIn(out)))
      setOpenIds((s) => toggleIn(s, test.id, true))
      if (out.is_mock) toast('Mock AI analysis: canned text, not a real explanation', 'info')
    } catch (e) {
      toast(errorMessage(e), 'fail')
    } finally {
      setAnalysing((s) => toggleIn(s, test.id, false))
    }
  }

  async function copySuggestions(test: TestCase) {
    try {
      await navigator.clipboard.writeText(test.analysis?.suggestions.join('\n') ?? '')
      toast('Suggestions copied')
    } catch {
      toast('Could not copy: the browser blocked clipboard access', 'fail')
    }
  }

  async function moreTests() {
    if (!requestId) return
    setGenerating(true)
    try {
      const out = await generateTests(requestId)
      const n = out.created.length
      toast(n ? `${n} new test${n === 1 ? '' : 's'} proposed${out.is_mock ? ' (mock AI)' : ''} · review before running`
        : `No new tests: ${out.duplicates} already existed, ${out.discarded} were invalid.`, n ? 'ai' : 'info')
      reload()
    } catch (e) {
      toast(errorMessage(e), 'fail')
    } finally {
      setGenerating(false)
    }
  }

  const filters: [Filter, string, number][] = [['all', 'All', tests.length], ['fail', 'Failed', failed], ['pass', 'Passed', passed], ['pending', 'Pending', count('pending')]]

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>Test results</h1>
          <p>
            <span className="mono">{endpoint ?? (requestId ? `Request #${requestId}` : 'All requests')}</span> · {tests.length} test{tests.length === 1 ? '' : 's'}
            {' '}· generated by <span className="src-ai">{generatedBy}</span>
          </p>
        </div>
        <div className="actions">
          <Button icon="plus" onClick={() => toast('Writing tests by hand in the app comes later. For now use POST /tests in Swagger (127.0.0.1:8000/docs).', 'info')}>Add test</Button>
          <Button variant="ai" icon="ai-pulse" disabled={!requestId || generating} onClick={moreTests}>{generating ? 'Generating…' : 'More tests'}</Button>
          <Button variant="primary" icon="play" loading={running.size > 0} onClick={() => run([...selected])}>Approve &amp; run {selected.size}</Button>
        </div>
      </div>

      <div className="card run-summary">
        <div><span className="label">Total</span><b>{tests.length}</b></div>
        <div><span className="label">Passed</span><b style={{ color: 'var(--pass)' }}>{passed}</b></div>
        <div><span className="label">Failed</span><b style={{ color: 'var(--fail)' }}>{failed}</b></div>
        <div><span className="label">Pending</span><b className="muted">{pending}</b></div>
        <div><span className="label">Duration</span><b>{shownResults.length ? (durationMs / 1000).toFixed(2) : '—'}<small className="muted" style={{ fontSize: 13 }}> s</small></b></div>
        <div className="progress" aria-hidden="true">
          <i style={{ flex: passed, background: 'var(--pass)' }} />
          <i style={{ flex: failed, background: 'var(--fail)' }} />
          <i style={{ flex: pending, background: 'var(--line-strong)' }} />
        </div>
      </div>

      <div className="toolbar" role="group" aria-label="Filter tests">
        {filters.map(([id, label, n]) => (
          <Chip key={id} pressed={filter === id} onClick={() => setFilter(id)}>{label} <span className="faint mono">{n}</span></Chip>
        ))}
        <span className="grow" />
        <label className="row muted" style={{ fontSize: 12 }}>
          <input type="checkbox" className="check" checked={tests.length > 0 && selected.size === tests.length}
            onChange={(e) => setSelected(e.target.checked ? new Set(tests.map((t) => t.id)) : new Set())} />
          Select all
        </label>
      </div>

      {load.phase === 'loading' ? (
        <div className="card"><div className="pane-body"><Skeleton label="Loading tests…" /></div></div>
      ) : load.phase === 'error' ? (
        <EmptyState variant="card" illustration={errorConnection} title="Could not load tests" action={<Button onClick={reload}>Try again</Button>}>
          {load.message}
        </EmptyState>
      ) : tests.length === 0 ? (
        <EmptyState variant="card" illustration={emptyTests} title="No tests yet">
          Send a request in the workspace, then click Generate tests. AI proposals appear here for your review.
        </EmptyState>
      ) : shown.length === 0 ? (
        <EmptyState variant="card" illustration={emptyTests} title={['No', FILTER_EMPTY_WORD[filter], 'tests'].filter(Boolean).join(' ')}>
          Nothing matches this filter.
        </EmptyState>
      ) : (
        shown.map((test) => (
          <TestItem
            key={test.id}
            test={test}
            index={tests.indexOf(test) + 1}
            open={openIds.has(test.id)}
            approved={selected.has(test.id)}
            editing={editingId === test.id}
            analysing={analysing.has(test.id)}
            onToggleOpen={() => setOpenIds((s) => toggleIn(s, test.id, !s.has(test.id)))}
            onToggleApproved={(on) => setSelected((s) => toggleIn(s, test.id, on))}
            onEdit={() => { setEditingId(test.id); setOpenIds((s) => toggleIn(s, test.id, true)) }}
            onCancelEdit={() => setEditingId(null)}
            onSave={(rulesJson) => save(test, rulesJson)}
            onRerun={() => run([test.id])}
            onRemove={() => remove(test)}
            onCopyFix={() => copySuggestions(test)}
            onAskAi={() => explain(test)}
          />
        ))
      )}
    </div>
  )
}

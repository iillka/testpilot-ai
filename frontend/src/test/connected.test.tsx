import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { AIStatusOut, DashboardOut, ExecuteResponseOut, HistoryDetailOut, HistoryItemOut, SettingsOut, TestCaseOut } from '../api/types'
import { apiError, fakeBackend, reply } from './fakeBackend'
import { renderApp } from './renderApp'

const main = () => within(screen.getByRole('main'))
const urlBox = () => screen.getByRole('textbox', { name: 'Request URL' }) as HTMLInputElement
const MOCK_USER = 'http://127.0.0.1:8001/users/2'

afterEach(() => {
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

const EXECUTE_OK: ExecuteResponseOut = {
  response: { status: 200, headers: [['content-type', 'application/json']], body_kind: 'json', body_json: { id: 2, role: 'member' }, body_text: null, size_bytes: 40 },
  error: null, time_ms: 42, redirects: 0, final_url: MOCK_USER, history_id: 7,
}

const DETAIL: HistoryDetailOut = {
  id: 7,
  request: {
    method: 'GET', url: MOCK_USER, query_params: [['verbose', '1']],
    headers: [['Accept', 'application/json'], ['X-Session', '[REDACTED]']], body: null, auth_type: 'none', created_at: '2026-11-30T09:00:00Z',
  },
  response: {
    status_code: 200, headers: [['content-type', 'application/json']], body_kind: 'json', body: '{"id": 2, "role": "member"}',
    size_bytes: 40, time_ms: 17, redirects: 0, final_url: MOCK_USER, error_code: null, error_message: null,
  },
}

function testOut(fields: Partial<TestCaseOut> & Pick<TestCaseOut, 'id' | 'name'>): TestCaseOut {
  return {
    request_id: 7, category: 'normal', source: 'manual', is_mock: false, status: 'approved', execution_mode: 'validates_existing_response',
    request: null, assertions: [{ type: 'status_code', expected: 200 }], rules: ['status == 200'], review: null, last_result: null,
    created_at: '2026-11-30T09:00:00Z', updated_at: '2026-11-30T09:00:00Z', ...fields,
  }
}

const MANUAL = testOut({ id: 1, name: 'Returns 200' })
const AI_GET = testOut({
  id: 2, name: 'Unknown user is 404', source: 'ai', status: 'pending', category: 'negative', execution_mode: 'sends_new_request',
  request: { method: 'GET', url: 'http://127.0.0.1:8001/users/999999', query_params: [], headers: [], body: null },
  assertions: [{ type: 'status_code', expected: 404 }], rules: ['status == 404'],
  review: { method: 'GET', full_url: 'http://127.0.0.1:8001/users/999999', headers: [], body: null, writes_data: false, auth: 'Credentials are given when running.' },
})
const AI_POST = testOut({
  id: 3, name: 'Create without role', source: 'ai', is_mock: true, status: 'pending', category: 'negative', execution_mode: 'sends_new_request',
  request: { method: 'POST', url: 'http://127.0.0.1:8001/users', query_params: [], headers: [], body: '{"name": "x"}' },
  assertions: [{ type: 'status_code', expected: 422 }], rules: ['status == 422'],
  review: { method: 'POST', full_url: 'http://127.0.0.1:8001/users', headers: [['Content-Type', 'application/json']], body: '{"name": "x"}', writes_data: true, auth: 'Credentials are given when running.' },
})

function resultsBackend(tests: TestCaseOut[], passing: number[] = []) {
  const store = new Map(tests.map((t) => [t.id, { ...t }]))
  return fakeBackend({
    'GET /tests': () => [...store.values()],
    'GET /requests/:id': () => DETAIL,
    'POST /tests/:id/approve': (c) => {
      const id = Number(c.path.split('/')[2])
      store.set(id, { ...store.get(id)!, status: 'approved' })
      return store.get(id)
    },
    'PATCH /tests/:id': (c) => {
      const id = Number(c.path.split('/')[2])
      const body = c.body as { assertions: unknown[] }
      store.set(id, { ...store.get(id)!, assertions: body.assertions as TestCaseOut['assertions'], rules: ['status == 201'], status: store.get(id)!.source === 'ai' ? 'pending' : 'approved' })
      return store.get(id)
    },
    'DELETE /tests/:id': (c) => { store.delete(Number(c.path.split('/')[2])); return reply(204) },
    'POST /tests/run': (c) => {
      const ids = (c.body as { test_ids: number[] }).test_ids
      const results = ids.map((id, i) => ({
        id: 100 + i, test_case_id: id, name: store.get(id)!.name, passed: passing.includes(id), time_ms: 20, error_message: null,
        assertions: [{ rule: store.get(id)!.rules[0], passed: passing.includes(id), actual: '200', message: passing.includes(id) ? '' : 'Expected status 404, got 200.' }],
      }))
      const passed = results.filter((r) => r.passed).length
      return { id: 9, started_at: '2026-11-30T09:00:00Z', finished_at: '2026-11-30T09:00:01Z', total: ids.length, passed, failed: ids.length - passed, results }
    },
    'POST /results/:id/analyze': () => ({
      id: 5, test_result_id: 101, kind: 'failure_analysis', provider: 'mock', model: 'mock', is_mock: true,
      summary: 'User 999999 exists in the mock API.', causes: ['The id is not unknown.'], suggestions: ['Use an id that does not exist.'],
      confidence: 0.3, created_at: '2026-11-30T09:00:02Z', reused: false, notes: [],
    }),
    'POST /tests/generate': () => ({ analysis_id: 1, provider: 'gemini', model: 'gemini-3.5-flash-lite', is_mock: false, created: [{ test: AI_GET, rationale: '', fails_on_saved_response: [] }], discarded: 0, duplicates: 0, body_included: true, notes: [] }),
  })
}


describe('Workspace (connected)', () => {
  it('starts with a blank request and no response, never mock data', () => {
    fakeBackend({})
    renderApp('/workspace')
    expect(urlBox().value).toBe('')
    expect(main().getByRole('heading', { name: 'No response yet' })).toBeInTheDocument()
  })

  it('keeps URL and params in sync both ways', async () => {
    fakeBackend({})
    const { user } = renderApp('/workspace')
    await user.type(urlBox(), 'https://api.example.com/items?q=1&page=2')
    expect(screen.getByRole('textbox', { name: 'page value' })).toHaveValue('2')
    await user.click(screen.getByRole('checkbox', { name: 'Send page' }))
    expect(urlBox().value).toBe('https://api.example.com/items?q=1')
  })

  it('refuses a URL that is not http(s) without calling the backend', async () => {
    const api = fakeBackend({})
    const { user } = renderApp('/workspace')
    await user.type(urlBox(), 'ftp://files.example.com{Enter}')
    expect(await screen.findByText('Enter a full URL starting with http:// or https://')).toBeInTheDocument()
    expect(api.called('POST /requests/execute')).toHaveLength(0)
  })

  it('sends through the backend and shows the real response', async () => {
    const api = fakeBackend({ 'POST /requests/execute': () => EXECUTE_OK })
    const { user } = renderApp('/workspace')
    await user.type(urlBox(), `${MOCK_USER}?verbose=1`)
    await user.click(main().getByRole('button', { name: 'Send' }))
    expect(await screen.findByText('200 OK · 42 ms')).toBeInTheDocument()
    expect(main().getByRole('region', { name: 'Response' })).toHaveTextContent('"member"')
    expect(api.called('POST /requests/execute')[0].body).toEqual({
      method: 'GET', url: MOCK_USER, query_params: [{ enabled: true, key: 'verbose', value: '1' }], headers: [],
      body: null, auth: { type: 'none' }, confirm_write: false,
    })
  })

  it('also sends with Ctrl+Enter', async () => {
    const api = fakeBackend({ 'POST /requests/execute': () => EXECUTE_OK })
    const { user } = renderApp('/workspace')
    await user.type(urlBox(), MOCK_USER)
    await user.keyboard('{Control>}{Enter}{/Control}')
    expect(await screen.findByText('200 OK · 42 ms')).toBeInTheDocument()
    expect(api.called('POST /requests/execute')).toHaveLength(1)
  })

  it('asks before sending a request that can change data', async () => {
    const confirm = vi.spyOn(window, 'confirm').mockReturnValueOnce(false).mockReturnValueOnce(true)
    const api = fakeBackend({ 'POST /requests/execute': () => EXECUTE_OK })
    const { user } = renderApp('/workspace')
    await user.selectOptions(screen.getByRole('combobox', { name: 'HTTP method' }), 'DELETE')
    await user.type(urlBox(), MOCK_USER)
    await user.click(main().getByRole('button', { name: 'Send' }))
    expect(confirm.mock.calls[0][0]).toMatch(/^Send this DELETE request to http:\/\/127\.0\.0\.1:8001\/users\/2\? .*can create, change or delete data/)
    expect(api.called('POST /requests/execute')).toHaveLength(0)
    await user.click(main().getByRole('button', { name: 'Send' }))
    await screen.findByText('200 OK · 42 ms')
    expect(api.called('POST /requests/execute')[0].body).toMatchObject({ method: 'DELETE', confirm_write: true })
  })

  it('sends credentials only when complete, and only to the backend', async () => {
    const api = fakeBackend({ 'POST /requests/execute': () => EXECUTE_OK })
    const { user } = renderApp('/workspace')
    await user.type(urlBox(), MOCK_USER)
    await user.click(screen.getByRole('tab', { name: 'Authorization' }))
    await user.selectOptions(screen.getByLabelText('Type'), 'bearer')
    await user.click(main().getByRole('button', { name: 'Send' }))
    expect(await screen.findByText('Enter a token, or choose “No auth”.')).toBeInTheDocument()
    expect(api.called('POST /requests/execute')).toHaveLength(0)
    await user.type(screen.getByLabelText('Token'), 'test-token-123')
    await user.click(main().getByRole('button', { name: 'Send' }))
    await screen.findByText('200 OK · 42 ms')
    expect(api.called('POST /requests/execute')[0].body).toMatchObject({ auth: { type: 'bearer', token: 'test-token-123', prefix: 'Bearer' } })
  })

  it('shows why there is no response: unreachable API, blocked URL, stopped backend', async () => {
    let answer: Response | ExecuteResponseOut = { ...EXECUTE_OK, response: null, error: { code: 'dns_failed', message: 'The host name could not be resolved.' } }
    fakeBackend({ 'POST /requests/execute': () => answer })
    const { user } = renderApp('/workspace')
    await user.type(urlBox(), 'https://down.example.com/health{Enter}')
    expect(await screen.findByRole('heading', { name: 'Could not reach down.example.com' })).toBeInTheDocument()
    expect(main().getByText('The host name could not be resolved.')).toBeInTheDocument()

    answer = apiError(400, 'url_blocked', 'This address is private or internal, so TestPilot blocks it.')
    await user.click(main().getByRole('button', { name: 'Send' }))
    expect(await screen.findByRole('heading', { name: 'Request blocked' })).toBeInTheDocument()
    expect(main().getByText(/private or internal/)).toBeInTheDocument()

    vi.unstubAllGlobals()
    fakeBackend({}, { down: true })
    await user.click(main().getByRole('button', { name: 'Send' }))
    expect(await screen.findByRole('heading', { name: 'TestPilot backend not reachable' })).toBeInTheDocument()
  })

  it('generates tests from the saved request and opens them for review', async () => {
    const backend = fakeBackend({
      'POST /requests/execute': () => EXECUTE_OK,
      'POST /tests/generate': () => ({ analysis_id: 1, provider: 'gemini', model: 'gemini-3.5-flash-lite', is_mock: false, created: [{ test: AI_GET, rationale: '', fails_on_saved_response: [] }], discarded: 0, duplicates: 0, body_included: true, notes: [] }),
      'GET /tests': () => [MANUAL, AI_GET],
      'GET /requests/:id': () => DETAIL,
    })
    const { user } = renderApp('/workspace')
    await user.type(urlBox(), MOCK_USER)
    await user.click(main().getByRole('button', { name: 'Generate tests' }))
    expect(await screen.findByText(/Send the request first/)).toBeInTheDocument()
    expect(backend.called('POST /tests/generate')).toHaveLength(0)

    await user.click(main().getByRole('button', { name: 'Send' }))
    await screen.findByText('200 OK · 42 ms')
    await user.click(main().getByRole('button', { name: 'Generate tests' }))
    expect(await screen.findByText('1 test proposed · review before running')).toBeInTheDocument()
    expect(backend.called('POST /tests/generate')[0].body).toEqual({ request_id: 7 })
    expect(await main().findByRole('heading', { name: 'Test results' })).toBeInTheDocument()
    expect(backend.called('GET /tests')[0].query.get('request_id')).toBe('7')
  })

  it('reports AI problems from generation and stays on the page', async () => {
    fakeBackend({
      'POST /requests/execute': () => EXECUTE_OK,
      'POST /tests/generate': () => apiError(429, 'ai_rate_limited', "Gemini's free tier allows only a few requests per minute. Wait a minute and try again."),
    })
    const { user } = renderApp('/workspace')
    await user.type(urlBox(), `${MOCK_USER}{Enter}`)
    await screen.findByText('200 OK · 42 ms')
    await user.click(main().getByRole('button', { name: 'Generate tests' }))
    expect(await screen.findByText(/only a few requests per minute/)).toBeInTheDocument()
    expect(main().getByRole('button', { name: 'Generate tests' })).toBeEnabled()
    expect(urlBox()).toBeInTheDocument()
  })

  it('copies the response body and shows only the total time', async () => {
    fakeBackend({ 'POST /requests/execute': () => EXECUTE_OK })
    const { user } = renderApp('/workspace')
    await user.type(urlBox(), `${MOCK_USER}{Enter}`)
    await screen.findByText('200 OK · 42 ms')
    await user.click(main().getByRole('button', { name: 'Copy response' }))
    expect(await navigator.clipboard.readText()).toContain('"role": "member"')
    await user.click(screen.getByRole('tab', { name: 'Timing' }))
    const panel = screen.getByRole('tabpanel', { name: 'Timing' })
    expect(panel).toHaveTextContent('42 ms')
    expect(panel).not.toHaveTextContent(/DNS|TLS|TTFB/i)
  })
})


describe('Opening a saved request', () => {
  it('loads it from history, never re-sends a redacted secret, and shows the saved response', async () => {
    fakeBackend({
      'GET /requests': () => ({ items: [historyItem(7, 'GET', MOCK_USER, 200)], total: 1, limit: 200, offset: 0 }),
      'GET /requests/:id': () => DETAIL,
    })
    const { user } = renderApp('/history')
    await user.click(await screen.findByRole('row', { name: `Open GET ${MOCK_USER} in the workspace` }))
    await waitFor(() => expect(urlBox().value).toBe(`${MOCK_USER}?verbose=1`))
    expect(await screen.findByText('1 secret value was not saved. Re-enter it before sending.')).toBeInTheDocument()
    expect(main().getByRole('region', { name: 'Response' })).toHaveTextContent('"member"')
    await user.click(within(main().getByRole('region', { name: 'Request' })).getByRole('tab', { name: /Headers/ }))
    expect(screen.getByRole('checkbox', { name: 'Send X-Session' })).not.toBeChecked()
    expect(screen.getByRole('textbox', { name: 'X-Session value' })).toHaveValue('')
  })
})


describe('Test results (connected)', () => {
  it('shows the tests of one request with readable rules and approval state', async () => {
    resultsBackend([MANUAL, AI_GET, AI_POST])
    renderApp('/results?request=7')
    expect(await screen.findByRole('article', { name: 'Unknown user is 404' })).toBeInTheDocument()
    expect(main().getByText(`GET ${MOCK_USER}`)).toBeInTheDocument()
    expect(document.querySelector('.run-summary')).toHaveTextContent('Total3')
    const pending = screen.getByRole('article', { name: 'Unknown user is 404' })
    expect(within(pending).getByText('· needs approval')).toBeInTheDocument()
    expect(within(screen.getByRole('article', { name: 'Returns 200' })).queryByText('· needs approval')).not.toBeInTheDocument()
    expect(within(pending).getByRole('button', { name: 'Approve & run' })).toBeInTheDocument()
    expect(within(screen.getByRole('article', { name: 'Returns 200' })).getByRole('button', { name: 'Re-run' })).toBeInTheDocument()
    expect(within(screen.getByRole('article', { name: 'Create without role' })).getByText('Mock AI')).toBeInTheDocument()
    expect(screen.getByRole('textbox', { name: 'Assertion rules for test 2' })).toHaveValue('status == 404')
    expect(main().getByRole('button', { name: 'Approve & run 1' })).toBeInTheDocument()
  })

  it('shows the exact request before approving, then runs with the deterministic engine', async () => {
    const confirm = vi.spyOn(window, 'confirm').mockReturnValue(true)
    const api = resultsBackend([MANUAL, AI_GET], [1])
    const { user } = renderApp('/results?request=7')
    await user.click(await screen.findByRole('checkbox', { name: 'Approve test 2' }))
    await user.click(main().getByRole('button', { name: 'Approve & run 2' }))
    expect(await screen.findByText('2 tests run · 1 failed')).toBeInTheDocument()
    expect(confirm).toHaveBeenCalledTimes(1)
    expect(confirm.mock.calls[0][0]).toContain('GET http://127.0.0.1:8001/users/999999')
    expect(confirm.mock.calls[0][0]).toContain('status == 404')
    expect(api.called('POST /tests/:id/approve').map((c) => [c.path, c.body])).toEqual([['/tests/2/approve', { confirm_write: false }]])
    expect(api.called('POST /tests/run')[0].body).toEqual({ test_ids: [1, 2], confirm_writes: false })
    expect(document.querySelector('.run-summary')).toHaveTextContent('Passed1')
    expect(within(screen.getByRole('article', { name: 'Unknown user is 404' })).getByText('Failed')).toBeInTheDocument()
  })

  it('does nothing when approval is declined', async () => {
    vi.spyOn(window, 'confirm').mockReturnValue(false)
    const api = resultsBackend([AI_GET])
    const { user } = renderApp('/results?request=7')
    await user.click(await screen.findByRole('checkbox', { name: 'Approve test 1' }))
    await user.click(main().getByRole('button', { name: 'Approve & run 1' }))
    expect(await screen.findByText('Nothing to run: no test was approved')).toBeInTheDocument()
    expect(api.called('POST /tests/:id/approve')).toHaveLength(0)
    expect(api.called('POST /tests/run')).toHaveLength(0)
  })

  it('needs extra confirmations for a request that can change data', async () => {
    const confirm = vi.spyOn(window, 'confirm').mockReturnValue(true)
    const api = resultsBackend([AI_POST])
    const { user } = renderApp('/results?request=7')
    await user.click(await screen.findByRole('checkbox', { name: 'Approve test 1' }))
    await user.click(main().getByRole('button', { name: 'Approve & run 1' }))
    await screen.findByText('1 test run · 1 failed')
    const messages = confirm.mock.calls.map((c) => String(c[0]))
    expect(messages[0]).toContain('POST http://127.0.0.1:8001/users\nContent-Type: application/json\n\n{"name": "x"}')
    expect(messages[1]).toMatch(/sends a POST request, which can create, change or delete data/)
    expect(messages[2]).toMatch(/1 of these tests send POST\/PUT\/PATCH\/DELETE requests/)
    expect(api.called('POST /tests/:id/approve')[0].body).toEqual({ confirm_write: true })
    expect(api.called('POST /tests/run')[0].body).toMatchObject({ confirm_writes: true })
  })

  it('stops before a write is approved if the second confirmation is declined', async () => {
    vi.spyOn(window, 'confirm').mockReturnValueOnce(true).mockReturnValueOnce(false)
    const api = resultsBackend([AI_POST])
    const { user } = renderApp('/results?request=7')
    await user.click(await screen.findByRole('checkbox', { name: 'Approve test 1' }))
    await user.click(main().getByRole('button', { name: 'Approve & run 1' }))
    await screen.findByText('Nothing to run: no test was approved')
    expect(api.called('POST /tests/:id/approve')).toHaveLength(0)
  })

  it('shows the request a test sends in its details', async () => {
    resultsBackend([AI_POST])
    const { user } = renderApp('/results?request=7')
    const card = await screen.findByRole('article', { name: 'Create without role' })
    await user.click(within(card).getByRole('button', { name: /Create without role/ }))
    expect(within(card).getByText('Request this test sends · can change data')).toBeInTheDocument()
    expect(within(card).getByText(/POST http:\/\/127\.0\.0\.1:8001\/users/)).toBeInTheDocument()
  })

  it('edits rules as JSON and rejects invalid JSON', async () => {
    const api = resultsBackend([MANUAL, AI_GET])
    const { user } = renderApp('/results?request=7')
    const card = await screen.findByRole('article', { name: 'Unknown user is 404' })
    await user.click(within(card).getByRole('button', { name: 'Edit' }))
    const editor = within(card).getByRole('textbox', { name: 'Assertion rules for test 2' })
    expect(editor).toHaveValue(JSON.stringify(AI_GET.assertions, null, 2))
    await user.clear(editor)
    await user.click(editor)
    await user.paste('not json')
    await user.click(within(card).getByRole('button', { name: 'Save' }))
    expect(await screen.findByText(/The rules must be valid JSON/)).toBeInTheDocument()
    expect(api.called('PATCH /tests/:id')).toHaveLength(0)

    await user.clear(editor)
    await user.paste('[{"type": "status_code", "expected": 201}]')
    await user.click(within(card).getByRole('button', { name: 'Save' }))
    expect(await screen.findByText('Test updated · approve it again before it runs')).toBeInTheDocument()
    expect(api.called('PATCH /tests/:id')[0].body).toEqual({ assertions: [{ type: 'status_code', expected: 201 }] })
    expect(within(card).getByRole('textbox', { name: 'Assertion rules for test 2' })).toHaveValue('status == 201')
  })

  it('asks before deleting a test', async () => {
    vi.spyOn(window, 'confirm').mockReturnValueOnce(false).mockReturnValueOnce(true)
    const api = resultsBackend([MANUAL, AI_GET])
    const { user } = renderApp('/results?request=7')
    const card = await screen.findByRole('article', { name: 'Unknown user is 404' })
    await user.click(within(card).getByRole('button', { name: 'Remove' }))
    expect(api.called('DELETE /tests/:id')).toHaveLength(0)
    await user.click(within(card).getByRole('button', { name: 'Remove' }))
    await waitFor(() => expect(screen.queryByRole('article', { name: 'Unknown user is 404' })).not.toBeInTheDocument())
    expect(api.called('DELETE /tests/:id')[0].path).toBe('/tests/2')
  })

  it('explains a failed test with AI on request, labelled as mock', async () => {
    const api = resultsBackend([MANUAL], [])
    const { user } = renderApp('/results?request=7')
    await screen.findByRole('article', { name: 'Returns 200' })
    await user.click(main().getByRole('button', { name: 'Approve & run 1' }))
    await screen.findByText('1 test run · 1 failed')
    const card = screen.getByRole('article', { name: 'Returns 200' })
    await user.click(within(card).getByRole('button', { name: 'Ask AI' }))
    expect(await within(card).findByText('User 999999 exists in the mock API.')).toBeInTheDocument()
    expect(within(card).getByText('The id is not unknown.')).toBeInTheDocument()
    expect(within(card).getByText('• Use an id that does not exist.')).toBeInTheDocument()
    expect(within(card).getAllByText('Mock AI').length).toBeGreaterThan(0)
    expect(screen.getByText('Mock AI analysis: canned text, not a real explanation')).toBeInTheDocument()
    expect(api.called('POST /results/:id/analyze')[0].path).toBe('/results/100/analyze')
  })

  it('asks the AI for more tests and reloads the list', async () => {
    const api = resultsBackend([MANUAL])
    const { user } = renderApp('/results?request=7')
    await screen.findByRole('article', { name: 'Returns 200' })
    await user.click(main().getByRole('button', { name: 'More tests' }))
    expect(await screen.findByText('1 new test proposed · review before running')).toBeInTheDocument()
    expect(api.called('POST /tests/generate')[0].body).toEqual({ request_id: 7 })
    await waitFor(() => expect(api.called('GET /tests').length).toBe(2))
  })

  it('shows stored results after a reload, and can explain a stored failure', async () => {
    const stored = (id: number, passed: boolean) => ({ id, test_case_id: 0, name: '', passed, time_ms: 30, error_message: null,
      assertions: [{ rule: 'status == 404', passed, actual: '200', message: passed ? '' : 'Expected status 404, got 200.' }] })
    const api = resultsBackend([{ ...MANUAL, last_result: stored(41, true) }, { ...AI_GET, status: 'approved', last_result: stored(42, false) }])
    const { user } = renderApp('/results?request=7')
    const failedCard = await screen.findByRole('article', { name: 'Unknown user is 404' })
    const summary = document.querySelector('.run-summary')!
    expect(summary).toHaveTextContent('Passed1')
    expect(summary).toHaveTextContent('Failed1')
    expect(summary).toHaveTextContent('Duration0.06')
    expect(within(failedCard).getByText('Failed')).toBeInTheDocument()
    await user.click(within(failedCard).getByRole('button', { name: /Unknown user is 404/ }))
    expect(within(failedCard).getByText('Expected status 404, got 200.')).toBeInTheDocument()
    await user.click(within(failedCard).getByRole('button', { name: 'Ask AI' }))
    await within(failedCard).findByText('User 999999 exists in the mock API.')
    expect(api.called('POST /results/:id/analyze')[0].path).toBe('/results/42/analyze')
    expect(api.called('POST /tests/run')).toHaveLength(0)
  })

  it('refuses to run with nothing selected', async () => {
    resultsBackend([AI_GET])
    const { user } = renderApp('/results?request=7')
    await screen.findByRole('article', { name: 'Unknown user is 404' })
    await user.click(main().getByRole('button', { name: 'Approve & run 0' }))
    expect(screen.getByText('Select at least one test to run')).toBeInTheDocument()
  })

  it('shows empty and error states', async () => {
    fakeBackend({ 'GET /tests': () => [] })
    const view = renderApp('/results')
    expect(await main().findByRole('heading', { name: 'No tests yet' })).toBeInTheDocument()
    expect(main().getByRole('button', { name: 'More tests' })).toBeDisabled()
    view.unmount()

    vi.unstubAllGlobals()
    fakeBackend({}, { down: true })
    renderApp('/results?request=7')
    expect(await main().findByRole('heading', { name: 'Could not load tests' })).toBeInTheDocument()
    expect(main().getByText(/Cannot reach the TestPilot backend/)).toBeInTheDocument()
  })
})


function historyItem(id: number, method: HistoryItemOut['method'], url: string, status: number | null, errorCode: string | null = null): HistoryItemOut {
  return { id, method, url, status_code: status, time_ms: status === null ? null : 120, size_bytes: 40, error_code: errorCode, created_at: new Date().toISOString() }
}

describe('History (connected)', () => {
  const rows = () => screen.getAllByRole('row').filter((r) => r.getAttribute('tabindex') === '0')
  const ITEMS = [
    historyItem(9, 'POST', 'http://127.0.0.1:8001/users', 201),
    historyItem(8, 'GET', 'https://down.example.com/health', null, 'dns_failed'),
    historyItem(7, 'GET', MOCK_USER, 200),
  ]

  it('lists requests from the backend, including ones without a response', async () => {
    const api = fakeBackend({ 'GET /requests': () => ({ items: ITEMS, total: 3, limit: 200, offset: 0 }) })
    renderApp('/history')
    await waitFor(() => expect(rows()).toHaveLength(3))
    expect(main().getByText(/3 requests · stored locally · secrets removed before saving/)).toBeInTheDocument()
    expect(screen.getAllByRole('columnheader').map((h) => h.textContent)).toEqual(['Time', 'Method', 'URL', 'Status', 'Duration'])
    expect(main().getByText('dns_failed')).toBeInTheDocument()
    const query = api.called('GET /requests')[0].query
    expect(query.get('limit')).toBe('200')
    expect(Date.parse(query.get('from')!)).toBeLessThan(Date.now())
  })

  it('sends the filters to the backend and waits for a pause in typing', async () => {
    const api = fakeBackend({ 'GET /requests': () => ({ items: [], total: 0, limit: 200, offset: 0 }) })
    const { user } = renderApp('/history')
    await main().findByRole('heading', { name: 'No requests yet' })
    await user.type(screen.getByRole('textbox', { name: 'Search history' }), 'users')
    await waitFor(() => expect(api.called('GET /requests').at(-1)!.query.get('q')).toBe('users'))
    expect(api.called('GET /requests').length).toBeLessThan(4)
    await user.selectOptions(screen.getByRole('combobox', { name: 'Method' }), 'POST')
    await user.selectOptions(screen.getByRole('combobox', { name: 'Status' }), 'error')
    await waitFor(() => {
      const last = api.called('GET /requests').at(-1)!.query
      expect([last.get('method'), last.get('status_class')]).toEqual(['POST', 'error'])
    })
    expect(main().getByRole('heading', { name: 'No requests match' })).toBeInTheDocument()
  })

  it('asks before clearing all history', async () => {
    const confirm = vi.spyOn(window, 'confirm').mockReturnValueOnce(false).mockReturnValueOnce(true)
    let items = ITEMS
    const api = fakeBackend({
      'GET /requests': () => ({ items, total: items.length, limit: 200, offset: 0 }),
      'DELETE /requests': () => { items = []; return { deleted: 3 } },
    })
    const { user } = renderApp('/history')
    await waitFor(() => expect(rows()).toHaveLength(3))
    await user.click(main().getByRole('button', { name: 'Clear' }))
    expect(confirm.mock.calls[0][0]).toMatch(/Delete ALL requests from history.*can't be undone/)
    expect(api.called('DELETE /requests')).toHaveLength(0)
    await user.click(main().getByRole('button', { name: 'Clear' }))
    expect(await main().findByRole('heading', { name: 'No requests yet' })).toBeInTheDocument()
    expect(api.called('DELETE /requests')[0].query.get('confirm')).toBe('true')
    expect(screen.getByText('History cleared · 3 requests deleted')).toBeInTheDocument()
  })

  it('exports the shown rows as JSON', async () => {
    fakeBackend({ 'GET /requests': () => ({ items: ITEMS, total: 3, limit: 200, offset: 0 }) })
    const createObjectURL = vi.fn(() => 'blob:history')
    Object.assign(URL, { createObjectURL, revokeObjectURL: vi.fn() })
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {})
    const { user } = renderApp('/history')
    await waitFor(() => expect(rows()).toHaveLength(3))
    await user.click(main().getByRole('button', { name: 'Export' }))
    expect(createObjectURL).toHaveBeenCalledTimes(1)
    expect(screen.getByText('Exported 3 requests')).toBeInTheDocument()
  })

  it('shows an error with a retry when the backend is down', async () => {
    fakeBackend({}, { down: true })
    const { user } = renderApp('/history')
    expect(await main().findByRole('heading', { name: 'Could not load history' })).toBeInTheDocument()
    vi.unstubAllGlobals()
    fakeBackend({ 'GET /requests': () => ({ items: ITEMS, total: 3, limit: 200, offset: 0 }) })
    await user.click(main().getByRole('button', { name: 'Try again' }))
    await waitFor(() => expect(rows()).toHaveLength(3))
  })
})


const DASH: DashboardOut = {
  range: '7d',
  kpis: { requests: { value: 4, delta: 300 }, tests: { value: 3, delta: null }, passed: { value: 2, delta: 100 }, failed: { value: 1, delta: -50 } },
  success_rate: 2 / 3,
  latency: { p50: 60, avg: 333, p95: 900, p99: 900 },
  series: {
    labels: ['Nov 24', 'Nov 25', 'Nov 26', 'Nov 27', 'Nov 28', 'Nov 29', 'Nov 30'],
    requests: [0, 0, 0, 0, 1, 1, 2], passed: [0, 0, 0, 0, 0, 0, 2], failed: [0, 0, 0, 0, 0, 0, 1], p95: [null, null, null, null, 0, 900, 60],
  },
  status_mix: [{ label: '2xx', value: 1, tone: 'pass' }, { label: '4xx', value: 1, tone: 'warn' }, { label: 'No response', value: 1, tone: 'faint' }],
  slowest: [{ method: 'POST', path: '127.0.0.1:8001/orders', p95: 900, count: 1 }, { method: 'GET', path: '127.0.0.1:8001/users/:id', p95: 60, count: 2 }],
  activity: [
    { kind: 'ai', text: 'Mock AI proposed **2 tests** for `GET /users/2`', meta: 'awaiting review', tone: 'ai', at: new Date(Date.now() - 3 * 60_000).toISOString() },
    { kind: 'run', text: 'Test run **#9** finished', meta: '1 passed · 1 failed', tone: 'fail', at: new Date(Date.now() - 60 * 60_000).toISOString() },
  ],
}

const EMPTY_DASH: DashboardOut = {
  ...DASH,
  kpis: { requests: { value: 0, delta: null }, tests: { value: 0, delta: null }, passed: { value: 0, delta: null }, failed: { value: 0, delta: null } },
  success_rate: null, latency: { p50: null, avg: null, p95: null, p99: null },
  series: { ...DASH.series, requests: [0, 0, 0, 0, 0, 0, 0], passed: [0, 0, 0, 0, 0, 0, 0], failed: [0, 0, 0, 0, 0, 0, 0], p95: [null, null, null, null, null, null, null] },
  status_mix: [], slowest: [], activity: [],
}

describe('Dashboard (connected)', () => {
  it('shows real statistics in the user\'s time zone', async () => {
    const api = fakeBackend({ 'GET /dashboard/stats': () => DASH })
    renderApp('/dashboard')
    expect(await main().findByText('Last 7 days · this computer')).toBeInTheDocument()
    const query = api.called('GET /dashboard/stats')[0].query
    expect(query.get('range')).toBe('7d')
    expect(query.get('utc_offset_minutes')).toBe(String(-new Date().getTimezoneOffset()))
    const kpis = document.querySelectorAll('.kpi')
    expect(kpis[0]).toHaveTextContent('API requests4▲ 300% vs previous 7d')
    expect(kpis[1]).toHaveTextContent('Tests executed3no earlier data')
    expect(kpis[3]).toHaveTextContent('▼ 50% vs previous 7d')
    expect(main().getByText(/67% passed/)).toBeInTheDocument()
    expect(main().getByText('No response')).toBeInTheDocument()
    expect(within(main().getByRole('region', { name: 'Slowest endpoints' })).getAllByText(/\d+ms$/)).toHaveLength(2)
    const feed = main().getByRole('region', { name: 'Recent activity' })
    expect(feed.querySelector('b')).toHaveTextContent('2 tests')
    expect(feed).toHaveTextContent('Mock AI proposed')
    expect(feed).toHaveTextContent('3m ago')
  })

  it('shows a tooltip for the hovered day', async () => {
    fakeBackend({ 'GET /dashboard/stats': () => DASH })
    const { container } = renderApp('/dashboard')
    await main().findByText('Last 7 days · this computer')
    const day = container.querySelector('.chart .bars g[data-i="6"]')!
    fireEvent.mouseEnter(day)
    const tip = container.querySelector('.chart-tip')!
    expect(tip).toHaveTextContent('Nov 30')
    expect(tip).toHaveTextContent('2 passed')
    expect(tip).toHaveTextContent('1 failed')
  })

  it('asks again for another range', async () => {
    const api = fakeBackend({ 'GET /dashboard/stats': (c) => ({ ...DASH, range: c.query.get('range') }) })
    const { user } = renderApp('/dashboard')
    await main().findByText('Last 7 days · this computer')
    await user.click(main().getByRole('button', { name: '30d' }))
    expect(await main().findByText('Last 30 days · this computer')).toBeInTheDocument()
    await waitFor(() => expect(api.called('GET /dashboard/stats').at(-1)!.query.get('range')).toBe('30d'))
  })

  it('says so when there is nothing yet', async () => {
    fakeBackend({ 'GET /dashboard/stats': () => EMPTY_DASH })
    renderApp('/dashboard')
    expect(await main().findByText('No requests in this period.')).toBeInTheDocument()
    expect(main().getByText('No answered requests in this period.')).toBeInTheDocument()
    expect(main().getByText('Nothing yet. Send a request from the workspace.')).toBeInTheDocument()
    expect(document.querySelector('.lat-stats')).toHaveTextContent('p50—ms')
  })

  it('shows an error with a retry when the backend is down', async () => {
    fakeBackend({}, { down: true })
    const { user } = renderApp('/dashboard')
    expect(await main().findByRole('heading', { name: 'Could not load statistics' })).toBeInTheDocument()
    vi.unstubAllGlobals()
    fakeBackend({ 'GET /dashboard/stats': () => DASH })
    await user.click(main().getByRole('button', { name: 'Try again' }))
    expect(await main().findByText(/67% passed/)).toBeInTheDocument()
  })

  it('"New request" opens the workspace', async () => {
    fakeBackend({ 'GET /dashboard/stats': () => DASH })
    const { user } = renderApp('/dashboard')
    await user.click(main().getByRole('link', { name: 'New request' }))
    expect(urlBox()).toBeInTheDocument()
  })
})


const SETTINGS: SettingsOut = {
  ai_provider: 'gemini', gemini_model: 'gemini-3.5-flash-lite', ai_temperature: 0.2, send_response_bodies: true,
  request_timeout_ms: 15000, follow_redirects: true, default_headers: [{ enabled: true, key: 'Accept', value: 'application/json' }],
  gemini_models: ['gemini-3.5-flash-lite', 'gemini-3.6-flash'], key_configured: true, verify_ssl: true,
  compatible_configured: false, compatible_model: null, compatible_server: null,
}

function aiStatus(fields: Partial<AIStatusOut> = {}): AIStatusOut {
  return { provider: 'gemini', model: 'gemini-3.5-flash-lite', is_mock: false, key_configured: true, state: 'unknown',
    message: 'Gemini key configured on the server. Not tested yet: use Test connection.', last_success_at: null, last_checked_at: null, ...fields }
}

function settingsBackend(initial: SettingsOut = SETTINGS, status: (check: boolean, s: SettingsOut) => AIStatusOut = () => aiStatus()) {
  let current = { ...initial }
  return fakeBackend({
    'GET /settings': () => current,
    'PUT /settings': (c) => {
      const change = c.body as Partial<SettingsOut>
      if (change.request_timeout_ms !== undefined && change.request_timeout_ms > 60000) return apiError(422, 'validation_error', 'Invalid request. request_timeout_ms: must be at most 60000')
      current = { ...current, ...change }
      return current
    },
    'GET /ai/status': (c) => status(c.query.get('check') === 'true', current),
    'GET /dashboard/stats': () => EMPTY_DASH,
  })
}

describe('Settings (connected)', () => {
  it('shows the saved settings: Gemini, an OpenAI-compatible option and a labelled Mock AI, no key field', async () => {
    settingsBackend()
    renderApp('/settings')
    expect(await screen.findByRole('radio', { name: /Google Gemini/ })).toHaveAttribute('aria-checked', 'true')
    expect(within(screen.getByRole('radiogroup', { name: 'AI provider' })).getAllByRole('radio').map((r) => r.querySelector('b')?.textContent)).toEqual(['Google Gemini', 'OpenAI-compatible', 'Mock AI'])
    expect(screen.getByRole('radio', { name: /Mock AI/ })).toHaveTextContent('always labelled “mock”')
    expect(screen.getByRole('combobox', { name: 'Gemini model' })).toHaveValue('gemini-3.5-flash-lite')
    expect(document.querySelector('input[type="password"]')).toBeNull()
    expect(main().getByText('Configured on the server: not checked yet')).toBeInTheDocument()
    expect(screen.getByRole('switch', { name: 'Send response bodies to AI' })).toBeChecked()
    expect(main().getByText(/confidential and personal data are never sent/)).toBeInTheDocument()
    expect(screen.getByRole('textbox', { name: 'Accept value' })).toHaveValue('application/json')
  })

  it('tests the connection with the real status endpoint', async () => {
    const api = settingsBackend(SETTINGS, (check) => (check ? aiStatus({ state: 'ready', message: 'Gemini key configured on the server. The last request succeeded.' }) : aiStatus()))
    const { user } = renderApp('/settings')
    await user.click(await main().findByRole('button', { name: 'Test connection' }))
    expect(await main().findByText('Connected')).toBeInTheDocument()
    expect(main().getByText(/The last request succeeded/)).toBeInTheDocument()
    expect(api.called('GET /ai/status').map((c) => c.query.get('check'))).toEqual([null, 'true'])
  })

  it('reports a missing key and cannot test without one', async () => {
    settingsBackend({ ...SETTINGS, key_configured: false }, () => aiStatus({ state: 'not_configured', key_configured: false,
      message: 'Gemini key not configured. Add GEMINI_API_KEY to .env and restart the backend. Manual testing works without AI.' }))
    renderApp('/settings')
    expect(await main().findByText('Not configured')).toBeInTheDocument()
    expect(main().getByText(/Add GEMINI_API_KEY to .env/)).toBeInTheDocument()
    expect(main().getByRole('button', { name: 'Test connection' })).toBeDisabled()
  })

  it('offers an OpenAI-compatible AI and shows its model and server, never a key', async () => {
    const configured = { ...SETTINGS, compatible_configured: true, compatible_model: 'llama3.1', compatible_server: 'localhost:11434' }
    const api = settingsBackend(configured, (check, s) => aiStatus({ provider: s.ai_provider, model: 'llama3.1', key_configured: true,
      state: check ? 'ready' : 'unknown', message: check ? 'llama3.1 at localhost:11434 is configured on the server. The last request succeeded.'
        : 'llama3.1 at localhost:11434 is configured on the server. Not tested yet: use Test connection.' }))
    const { user } = renderApp('/settings')
    await user.click(await screen.findByRole('radio', { name: /OpenAI-compatible/ }))
    await waitFor(() => expect(api.called('PUT /settings')[0].body).toEqual({ ai_provider: 'openai_compatible' }))
    expect(await main().findByText('llama3.1')).toBeInTheDocument()
    expect(main().getByText('at localhost:11434')).toBeInTheDocument()
    expect(screen.queryByRole('combobox', { name: 'Gemini model' })).not.toBeInTheDocument()
    expect(document.querySelector('input[type="password"]')).toBeNull()
    await user.click(main().getByRole('button', { name: 'Test connection' }))
    expect(await main().findByText('Connected')).toBeInTheDocument()
  })

  it('explains how to set up an OpenAI-compatible AI when none is configured', async () => {
    settingsBackend({ ...SETTINGS, ai_provider: 'openai_compatible' }, () => aiStatus({ provider: 'openai_compatible', model: '', key_configured: false,
      state: 'not_configured', message: 'No OpenAI-compatible AI configured. Set OPENAI_COMPAT_BASE_URL and OPENAI_COMPAT_MODEL in .env and restart the backend.' }))
    renderApp('/settings')
    expect(await main().findByText(/Add OPENAI_COMPAT_BASE_URL and OPENAI_COMPAT_MODEL to .env/)).toBeInTheDocument()
    expect(main().getByRole('button', { name: 'Test connection' })).toBeDisabled()
  })

  it('saves the provider choice at once and hides Gemini options for Mock AI', async () => {
    const api = settingsBackend()
    const { user } = renderApp('/settings')
    await user.click(await screen.findByRole('radio', { name: /Mock AI/ }))
    expect(await main().findByText('Mock results only')).toBeInTheDocument()
    expect(screen.queryByRole('combobox', { name: 'Gemini model' })).not.toBeInTheDocument()
    expect(api.called('PUT /settings')[0].body).toEqual({ ai_provider: 'mock' })
    expect(await main().findByText(/· saved/)).toBeInTheDocument()
  })

  it('saves switches and a valid timeout, never an invalid one', async () => {
    const api = settingsBackend()
    const { user } = renderApp('/settings')
    await user.click(await screen.findByRole('switch', { name: 'Send response bodies to AI' }))
    await waitFor(() => expect(api.called('PUT /settings').at(-1)!.body).toEqual({ send_response_bodies: false }))
    const timeout = screen.getByRole('textbox', { name: 'Timeout in milliseconds' })
    await user.clear(timeout)
    await user.type(timeout, '99')
    expect(timeout).toHaveAttribute('aria-invalid', 'true')
    expect(main().getByText('Enter 1000–60000')).toBeInTheDocument()
    await user.clear(timeout)
    await user.type(timeout, '5000')
    await waitFor(() => expect(api.called('PUT /settings').at(-1)!.body).toEqual({ request_timeout_ms: 5000 }))
    expect(api.called('PUT /settings').some((c) => (c.body as { request_timeout_ms?: number }).request_timeout_ms === 99)).toBe(false)
  })

  it('keeps SSL verification always on', async () => {
    settingsBackend()
    renderApp('/settings')
    const ssl = await screen.findByRole('switch', { name: 'Verify SSL certificates' })
    expect(ssl).toBeChecked()
    expect(ssl).toBeDisabled()
  })

  it('shows the backend\'s reason when a change is refused, and reloads what is saved', async () => {
    const api = fakeBackend({
      'GET /settings': () => SETTINGS,
      'GET /ai/status': () => aiStatus(),
      'PUT /settings': () => apiError(422, 'validation_error', 'Invalid request. default_headers: Authorization looks like a credential.'),
    })
    const { user } = renderApp('/settings')
    await user.click(await screen.findByRole('switch', { name: 'Follow redirects' }))
    expect(await screen.findByText(/looks like a credential/)).toBeInTheDocument()
    await waitFor(() => expect(api.called('GET /settings').length).toBe(2))
    expect(main().getByText(/· not saved/)).toBeInTheDocument()
  })

  it('shows an error with a retry when settings can\'t be loaded; appearance still works', async () => {
    fakeBackend({}, { down: true })
    const { user } = renderApp('/settings')
    expect(await main().findByText(/Could not load settings/)).toBeInTheDocument()
    await user.click(screen.getByRole('radio', { name: 'Dark' }))
    expect(document.documentElement.dataset.theme).toBe('dark')
  })
})

describe('Default headers in the workspace', () => {
  it('fills them into new requests, where they can be changed, and sends them', async () => {
    const api = fakeBackend({ 'GET /settings': () => SETTINGS, 'POST /requests/execute': () => EXECUTE_OK })
    const { user } = renderApp('/workspace')
    await user.click(screen.getByRole('tab', { name: /Headers/ }))
    expect(await screen.findByRole('textbox', { name: 'Accept value' })).toHaveValue('application/json')
    await user.type(urlBox(), `${MOCK_USER}{Enter}`)
    await screen.findByText('200 OK · 42 ms')
    expect(api.called('POST /requests/execute')[0].body).toMatchObject({ headers: [{ enabled: true, key: 'Accept', value: 'application/json' }] })
  })
})

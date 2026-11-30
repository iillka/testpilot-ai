export type ChatAction = 'Review tests' | 'View fix'

export interface ChatMessage {
  from: 'user' | 'ai'
  text: string
  action?: ChatAction
  thinking?: boolean
}

export const INITIAL_THREAD: ChatMessage[] = [
  { from: 'user', text: 'Generate tests for this endpoint, including auth and edge cases.' },
  {
    from: 'ai',
    text: 'I generated **8 tests** for `GET /v1/users/:id`: 1 happy path, 1 schema check, 2 auth, 1 negative, 1 validation, 1 edge case and 1 performance budget. Review them before running.',
    action: 'Review tests',
  },
]

const CANNED_REPLIES: Record<string, Omit<ChatMessage, 'from'>> = {
  'Generate tests': {
    text: 'I generated **8 tests** for `GET /v1/users/:id`: happy path, schema, 2× auth, 404, validation, edge case and a 300 ms performance budget. Review them before running.',
    action: 'Review tests',
  },
  'Explain failing tests': {
    text: '2 tests fail. **#3** gets `500` instead of `404` because the handler reads `user.profile` before a null check. **#5** returns data across tenants: tenant scoping middleware is missing on `/v1/users`.',
    action: 'View fix',
  },
  'Which endpoint is slowest?': {
    text: '`POST /v1/orders` has the highest p95 at **742 ms**, about 2× the workspace median. Most of it is time-to-first-byte, so the cost is server-side.',
  },
}

const FALLBACK_REPLY = 'This is mock data. In the real app this answer will come from the AI provider, using the current request, response and test context.'

export function mockReplyFor(question: string): ChatMessage {
  return { from: 'ai', ...(CANNED_REPLIES[question] ?? { text: FALLBACK_REPLY }) }
}

export const MOCK_CONTEXT: Partial<Record<string, string>> = {
  workspace: 'GET /v1/users/42',
  results: 'Users · CRUD',
}

export const MOCK_REPLY_DELAY_MS = 1100

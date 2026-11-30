import { vi } from 'vitest'

export interface FakeCall {
  method: string
  path: string
  query: URLSearchParams
  body: unknown
}

type Handler = (call: FakeCall) => unknown

export function reply(status: number, json?: unknown): Response {
  return json === undefined ? new Response(null, { status }) : new Response(JSON.stringify(json), { status, headers: { 'Content-Type': 'application/json' } })
}

export const apiError = (status: number, code: string, message: string) => reply(status, { error: { code, message } })

function matches(route: string, method: string, path: string): boolean {
  const [routeMethod, routePath] = route.split(' ')
  const pattern = new RegExp(`^${routePath.replace(/:[a-z_]+/g, '[^/]+')}$`)
  return routeMethod === method && pattern.test(path)
}

export function fakeBackend(routes: Record<string, Handler>, options: { down?: boolean } = {}) {
  const calls: FakeCall[] = []
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    if (options.down) throw new TypeError('Failed to fetch')
    const url = new URL(String(input))
    const call: FakeCall = {
      method: init?.method ?? 'GET',
      path: url.pathname.replace(/^\/api\/v1/, ''),
      query: url.searchParams,
      body: init?.body ? JSON.parse(String(init.body)) : undefined,
    }
    calls.push(call)
    const route = Object.keys(routes).find((r) => matches(r, call.method, call.path))
    if (!route) return apiError(404, 'no_fake_route', `No fake route for ${call.method} ${call.path}`)
    const out = routes[route](call)
    return out instanceof Response ? out : reply(200, out)
  })
  vi.stubGlobal('fetch', fetchMock)
  return {
    calls,
    called: (route: string) => calls.filter((c) => matches(route, c.method, c.path)),
  }
}

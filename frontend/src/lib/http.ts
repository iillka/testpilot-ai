export const HTTP_METHODS = ['GET', 'POST', 'PUT', 'PATCH', 'DELETE'] as const
export type HttpMethod = (typeof HTTP_METHODS)[number]

export function isWriteMethod(method: HttpMethod): boolean {
  return method !== 'GET'
}

export type Tone = 'pass' | 'fail' | 'warn' | 'info' | 'ai' | 'neutral'

export function statusTone(status: number): Tone {
  if (status >= 500) return 'fail'
  if (status >= 400) return 'warn'
  if (status >= 300) return 'info'
  return 'pass'
}

const STATUS_TEXT: Record<number, string> = {
  200: 'OK', 201: 'Created', 202: 'Accepted', 204: 'No Content',
  301: 'Moved Permanently', 302: 'Found', 304: 'Not Modified', 307: 'Temporary Redirect', 308: 'Permanent Redirect',
  400: 'Bad Request', 401: 'Unauthorized', 403: 'Forbidden', 404: 'Not Found', 405: 'Method Not Allowed',
  409: 'Conflict', 415: 'Unsupported Media Type', 422: 'Unprocessable', 429: 'Too Many Requests',
  500: 'Server Error', 502: 'Bad Gateway', 503: 'Service Unavailable', 504: 'Gateway Timeout',
}

export function statusText(status: number): string {
  return STATUS_TEXT[status] ?? ''
}

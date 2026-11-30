import type { HttpMethod } from '../../lib/http'

interface MethodBadgeProps {
  method: HttpMethod
  short?: boolean
}

export function MethodBadge({ method, short = false }: MethodBadgeProps) {
  return (
    <span className={`m m-${method}`} aria-label={short && method === 'DELETE' ? 'DELETE' : undefined}>
      {short && method === 'DELETE' ? 'DEL' : method}
    </span>
  )
}

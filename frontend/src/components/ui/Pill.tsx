import type { ReactNode } from 'react'
import { statusText, statusTone, type Tone } from '../../lib/http'

interface PillProps {
  tone: Tone
  dot?: boolean
  children: ReactNode
}

export function Pill({ tone, dot = true, children }: PillProps) {
  return (
    <span className={`pill pill-${tone}`}>
      {dot && <span className="dot" aria-hidden="true" />}
      {children}
    </span>
  )
}

export function StatusPill({ status }: { status: number }) {
  const text = statusText(status)
  return <Pill tone={statusTone(status)}>{text ? `${status} ${text}` : status}</Pill>
}

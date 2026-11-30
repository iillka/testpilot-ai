import type { ReactNode } from 'react'

interface ChipProps {
  pressed?: boolean
  onClick: () => void
  children: ReactNode
}

export function Chip({ pressed, onClick, children }: ChipProps) {
  return (
    <button className="chip" type="button" aria-pressed={pressed} onClick={onClick}>
      {children}
    </button>
  )
}

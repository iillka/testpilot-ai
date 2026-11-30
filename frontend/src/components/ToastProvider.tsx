import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react'
import { ToastContext, type ToastKind } from '../hooks/useToast'
import { Icon, type IconName } from './Icon'

interface ToastItem {
  id: number
  message: string
  kind: ToastKind
  leaving: boolean
}

export const TOAST_VISIBLE_MS = 2600
export const TOAST_FADE_MS = 250

const ICON: Record<ToastKind, IconName> = { pass: 'check-circle', fail: 'x-circle', info: 'check-circle', ai: 'ai-pulse' }
const COLOUR: Record<ToastKind, string> = { pass: 'var(--pass)', fail: 'var(--fail)', info: 'var(--info)', ai: 'var(--signal)' }

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<ToastItem[]>([])
  const nextId = useRef(0)
  const timers = useRef<number[]>([])

  useEffect(() => () => timers.current.forEach((t) => window.clearTimeout(t)), [])

  const toast = useCallback((message: string, kind: ToastKind = 'pass') => {
    const id = nextId.current++
    setToasts((list) => [...list, { id, message, kind, leaving: false }])
    timers.current.push(
      window.setTimeout(() => setToasts((list) => list.map((t) => (t.id === id ? { ...t, leaving: true } : t))), TOAST_VISIBLE_MS),
      window.setTimeout(() => setToasts((list) => list.filter((t) => t.id !== id)), TOAST_VISIBLE_MS + TOAST_FADE_MS),
    )
  }, [])

  return (
    <ToastContext.Provider value={toast}>
      {children}
      <div className="toasts" role="status" aria-live="polite">
        {toasts.map((t) => (
          <div key={t.id} className={t.leaving ? 'toast out' : 'toast'} data-kind={t.kind}>
            <span style={{ color: COLOUR[t.kind], display: 'inline-flex' }}><Icon name={ICON[t.kind]} /></span>
            <span>{t.message}</span>
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  )
}

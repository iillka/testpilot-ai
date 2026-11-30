import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { AssistantContext, type AskOptions, type AssistantContextValue } from '../hooks/useAssistant'
import { INITIAL_THREAD, MOCK_REPLY_DELAY_MS, mockReplyFor, type ChatMessage } from '../mocks/assistant'

interface AssistantProviderProps {
  onOpen: () => void
  children: ReactNode
}

export function AssistantProvider({ onOpen, children }: AssistantProviderProps) {
  const [thread, setThread] = useState<ChatMessage[]>(INITIAL_THREAD)
  const timers = useRef<number[]>([])
  const onOpenRef = useRef(onOpen)
  useEffect(() => { onOpenRef.current = onOpen })

  useEffect(() => () => timers.current.forEach((t) => window.clearTimeout(t)), [])

  const ask = useCallback((question: string, options: AskOptions = {}) => {
    onOpenRef.current()
    setThread((t) => [...t, { from: 'user', text: question }, { from: 'ai', thinking: true, text: options.thinking ?? 'Thinking…' }])
    timers.current.push(window.setTimeout(() => {
      setThread((t) => [...t.filter((m) => !m.thinking), mockReplyFor(question)])
      options.onDone?.()
    }, options.delayMs ?? MOCK_REPLY_DELAY_MS))
  }, [])

  const value = useMemo<AssistantContextValue>(() => ({ thread, ask }), [thread, ask])
  return <AssistantContext.Provider value={value}>{children}</AssistantContext.Provider>
}

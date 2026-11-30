import { createContext, useContext } from 'react'
import type { ChatMessage } from '../mocks/assistant'

export interface AskOptions {
  thinking?: string
  delayMs?: number
  onDone?: () => void
}

export interface AssistantContextValue {
  thread: ChatMessage[]
  ask: (question: string, options?: AskOptions) => void
}

export const AssistantContext = createContext<AssistantContextValue | null>(null)

export function useAssistant(): AssistantContextValue {
  const value = useContext(AssistantContext)
  if (!value) throw new Error('useAssistant must be used inside <AssistantProvider>')
  return value
}

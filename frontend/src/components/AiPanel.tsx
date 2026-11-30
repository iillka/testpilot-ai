import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from 'react'
import { useNavigate } from 'react-router'
import { useAssistant } from '../hooks/useAssistant'
import { MOCK_CONTEXT, type ChatAction } from '../mocks/assistant'
import type { PageRoute } from '../routes'
import { Icon } from './Icon'
import { RichText } from './RichText'

interface AiPanelProps {
  open: boolean
  route: PageRoute
  onClose: () => void
}

const ACTION_TARGET: Record<ChatAction, string> = { 'Review tests': '/results', 'View fix': '/results' }

function PulseLine() {
  return (
    <svg className="pulse-line" viewBox="0 0 48 20" fill="none" aria-hidden="true">
      <path d="M2 11h8l5-8 7 14 5-9 4 3h15" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  )
}

export function AiPanel({ open, route, onClose }: AiPanelProps) {
  const navigate = useNavigate()
  const { thread, ask } = useAssistant()
  const [draft, setDraft] = useState('')
  const threadRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    threadRef.current?.scrollTo?.({ top: threadRef.current.scrollHeight })
  }, [thread])

  function submit(event: FormEvent) {
    event.preventDefault()
    const question = draft.trim()
    if (!question) return
    setDraft('')
    ask(question)
  }

  function onDraftKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault()
      event.currentTarget.form?.requestSubmit()
    }
  }

  return (
    <aside className="ai-panel" id="aiPanel" aria-label="AI assistant" inert={!open}>
      <div className="ai-head">
        <Icon name="ai-pulse" className="icon ai-glyph" />
        <h2>Assistant</h2>
        <span className="model-tag" style={{ marginLeft: 6 }}>mock data</span>
        <button className="btn btn-ghost btn-icon" type="button" aria-label="Close assistant" style={{ marginLeft: 'auto' }} onClick={onClose}>
          <Icon name="x-circle" />
        </button>
      </div>

      <div className="ai-ctx">
        <Icon name="braces" className="icon icon-sm" />
        <span>Context</span>
        <code>{MOCK_CONTEXT[route.id] ?? route.title}</code>
      </div>

      <div className="ai-thread" ref={threadRef} aria-live="polite">
        {thread.map((message, i) =>
          message.from === 'user' ? (
            <div key={i} className="msg user"><RichText text={message.text} /></div>
          ) : (
            <div key={i} className="msg ai">
              <span className="who"><Icon name="ai-pulse" className="icon icon-sm" /></span>
              <div>
                {message.thinking ? (
                  <><PulseLine /><span className="muted" style={{ fontSize: 12 }}>{message.text}</span></>
                ) : (
                  <RichText text={message.text} />
                )}
                {message.action && (
                  <div className="act">
                    <button className="btn btn-sm" type="button" onClick={() => navigate(ACTION_TARGET[message.action!])}>
                      {message.action} <Icon name="send" className="icon icon-sm" />
                    </button>
                  </div>
                )}
              </div>
            </div>
          ),
        )}
      </div>

      <div className="suggests">
        {route.suggestions.map((s) => (
          <button key={s} className="chip" type="button" onClick={() => ask(s)}>{s}</button>
        ))}
      </div>

      <form className="ai-input" onSubmit={submit}>
        <label className="sr-only" htmlFor="aiText">Ask the assistant</label>
        <textarea
          id="aiText"
          rows={2}
          placeholder="Ask about this request, or describe tests to generate…"
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={onDraftKeyDown}
        />
        <div className="row">
          <span className="model-tag">↵ send · ⇧↵ new line</span>
          <button className="btn btn-primary btn-sm" type="submit" style={{ marginLeft: 'auto' }}>
            <Icon name="send" className="icon icon-sm" />Send
          </button>
        </div>
      </form>
    </aside>
  )
}

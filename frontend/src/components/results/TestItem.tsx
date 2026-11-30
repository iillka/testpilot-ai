import { useEffect, useRef, useState } from 'react'
import type { RequestReview, TestCase, TestStatus } from '../../types/api'
import { Icon, type IconName } from '../Icon'
import { Button } from '../ui/Button'
import { Tag } from '../ui/Tag'

interface TestItemProps {
  test: TestCase
  index: number
  open: boolean
  approved: boolean
  editing: boolean
  analysing?: boolean
  onToggleOpen: () => void
  onToggleApproved: (approved: boolean) => void
  onEdit: () => void
  onCancelEdit: () => void
  onSave: (rulesJson: string) => void
  onRerun: () => void
  onRemove: () => void
  onCopyFix: () => void
  onAskAi: () => void
}

const STATUS_ICON: Record<TestStatus, IconName> = { pass: 'check-circle', fail: 'x-circle', pending: 'timer', running: 'timer' }
const STATUS_LABEL: Record<TestStatus, string> = { pass: 'Passed', fail: 'Failed', pending: 'Pending', running: 'Running' }

function Suggestions({ items }: { items: string[] }) {
  return (
    <div className="diff" aria-label="Suggestions">
      {items.map((line, i) => <div key={i}>• {line}</div>)}
    </div>
  )
}

function reviewText(review: RequestReview): string {
  const lines = [`${review.method} ${review.fullUrl}`]
  for (const [name, value] of review.headers) lines.push(`${name}: ${value}`)
  if (review.body) lines.push('', review.body)
  return lines.join('\n')
}

export function reviewSummary(review: RequestReview): string {
  return `${reviewText(review)}\n\n${review.auth}`
}

export function TestItem(props: TestItemProps) {
  const { test, index, open, approved, editing } = props
  const [draft, setDraft] = useState(test.rulesJson)
  const editorRef = useRef<HTMLTextAreaElement>(null)

  useEffect(() => {
    if (editing) {
      setDraft(test.rulesJson)
      editorRef.current?.focus()
    }
  }, [editing, test.rulesJson])

  const detailId = `test-${test.id}-detail`
  const actualClass = test.status === 'fail' ? 'act bad' : test.status === 'pass' ? 'act good' : 'act'

  return (
    <article className={open ? 'test open' : 'test'} aria-label={test.name}>
      <div className="test-row" onClick={props.onToggleOpen}>
        <input type="checkbox" className="check" checked={approved} aria-label={`Approve test ${index}`}
          onClick={(e) => e.stopPropagation()} onChange={(e) => props.onToggleApproved(e.target.checked)} />
        <span title={STATUS_LABEL[test.status]}>
          <Icon name={STATUS_ICON[test.status]} className={`st ${test.status === 'running' ? 'pending' : test.status}`}
            style={test.status === 'running' ? { animation: 'spin .8s linear infinite' } : undefined} />
          <span className="sr-only">{STATUS_LABEL[test.status]}</span>
        </span>
        <button type="button" className="name" aria-expanded={open} aria-controls={detailId}
          onClick={(e) => { e.stopPropagation(); props.onToggleOpen() }}
          style={{ border: 0, background: 'none', padding: 0, textAlign: 'left', color: 'inherit', cursor: 'pointer' }}>
          <span className="faint mono" style={{ marginRight: 8 }}>#{index}</span>{test.name}
          {test.approval === 'pending' && <span className="muted"> · needs approval</span>}
        </button>
        <Tag>{test.category}</Tag>
        <Tag ai={test.source === 'ai'}>{test.source === 'ai' ? (test.isMock ? 'Mock AI' : 'AI') : 'Manual'}</Tag>
        <span className="ms">{test.timeMs != null ? `${test.timeMs} ms` : '—'}</span>
        <Icon name="chevron-down" className="icon chev-r" />
      </div>

      <div className="test-detail" id={detailId}>
        <div className="ea">
          <div className="exp"><span className="label">Expected</span><pre>{test.expected}</pre></div>
          <div className={actualClass}><span className="label">Actual</span><pre>{test.actual}</pre></div>
        </div>

        {test.review && (
          <div className="assert">
            <span className="label">{test.review.writesData ? 'Request this test sends · can change data' : 'Request this test sends'}</span>
            <pre className="code" style={{ whiteSpace: 'pre-wrap', wordBreak: 'break-word' }}>{reviewText(test.review)}</pre>
            <p className="muted" style={{ fontSize: 12, marginTop: 6 }}>{test.review.auth}</p>
          </div>
        )}

        <div className="assert">
          <span className="label">{editing ? 'Assertion rules (JSON)' : 'Assertion'}</span>
          <textarea ref={editorRef} className="code" rows={Math.max(1, (editing ? draft : test.assertion).split('\n').length)}
            readOnly={!editing} spellCheck={false} aria-label={`Assertion rules for test ${index}`}
            value={editing ? draft : test.assertion} onChange={(e) => setDraft(e.target.value)} />
        </div>

        {test.analysis && (
          <div className="analysis">
            <div className="analysis-head">
              <Icon name="ai-pulse" className="icon ai-glyph" />
              <h3>AI error analysis</h3>
              {test.analysis.isMock && <Tag ai>Mock AI</Tag>}
              {test.analysis.confidence !== null && (
                <span className="conf">
                  confidence
                  <span className="meter" aria-hidden="true"><i style={{ width: `${test.analysis.confidence * 100}%` }} /></span>
                  {Math.round(test.analysis.confidence * 100)}%
                </span>
              )}
            </div>
            <div className="analysis-body">
              <p>{test.analysis.summary}</p>
              {test.analysis.causes.length > 0 && (
                <div><span className="label">Likely causes</span>{test.analysis.causes.map((c, i) => <p key={i} style={{ marginTop: 4 }}>{c}</p>)}</div>
              )}
              {test.analysis.suggestions.length > 0 && (
                <div><span className="label">Suggestions</span><div style={{ marginTop: 6 }}><Suggestions items={test.analysis.suggestions} /></div></div>
              )}
            </div>
          </div>
        )}

        <div className="test-actions">
          {editing ? (
            <>
              <Button variant="primary" size="sm" icon="check-circle" disabled={!draft.trim()} onClick={() => props.onSave(draft.trim())}>Save</Button>
              <Button size="sm" onClick={props.onCancelEdit}>Cancel</Button>
            </>
          ) : (
            <>
              <Button size="sm" icon="edit" onClick={props.onEdit}>Edit</Button>
              <Button size="sm" icon="play" onClick={props.onRerun}>{test.approval === 'approved' ? 'Re-run' : 'Approve & run'}</Button>
            </>
          )}
          {test.analysis && <Button size="sm" icon="copy" onClick={props.onCopyFix}>Copy suggestions</Button>}
          {test.status === 'fail' && !test.analysis && (
            <Button variant="ai" size="sm" icon="ai-pulse" loading={props.analysing} onClick={props.onAskAi}>Ask AI</Button>
          )}
          <Button variant="ghost" size="sm" icon="trash" style={{ marginLeft: 'auto' }} onClick={props.onRemove}>Remove</Button>
        </div>
      </div>
    </article>
  )
}

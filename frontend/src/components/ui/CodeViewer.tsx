import type { ReactNode } from 'react'

interface CodeViewerProps {
  label: string
  json?: unknown
  text?: string
}

export function CodeViewer({ label, json, text = '' }: CodeViewerProps) {
  const isJson = json !== undefined
  const content = isJson ? renderJson(json) : [text]
  const lineCount = isJson ? (JSON.stringify(json, null, 2) ?? '').split('\n').length : text.split('\n').length
  return (
    <div className="editor">
      <div className="gutter" aria-hidden="true">{Array.from({ length: lineCount }, (_, i) => i + 1).join('\n')}</div>
      <pre tabIndex={0} aria-label={label}>{content}</pre>
    </div>
  )
}

export function renderJson(value: unknown): ReactNode[] {
  let seq = 0
  const span = (className: string, text: string) => <span key={seq++} className={className}>{text}</span>

  function walk(node: unknown, indent: number): ReactNode[] {
    const pad = '  '.repeat(indent)
    const padInner = '  '.repeat(indent + 1)
    if (node === null) return [span('j-z', 'null')]
    if (typeof node === 'string') return [span('j-s', JSON.stringify(node))]
    if (typeof node === 'number') return [span('j-n', String(node))]
    if (typeof node === 'boolean') return [span('j-b', String(node))]
    if (Array.isArray(node)) {
      if (node.length === 0) return [span('j-p', '[]')]
      const items = node.flatMap((item, i) => [padInner, ...walk(item, indent + 1), ...(i < node.length - 1 ? [span('j-p', ',')] : []), '\n'])
      return [span('j-p', '['), '\n', ...items, pad, span('j-p', ']')]
    }
    if (typeof node === 'object') {
      const entries = Object.entries(node as Record<string, unknown>)
      if (entries.length === 0) return [span('j-p', '{}')]
      const items = entries.flatMap(([key, item], i) => [
        padInner, span('j-k', JSON.stringify(key)), span('j-p', ':'), ' ',
        ...walk(item, indent + 1), ...(i < entries.length - 1 ? [span('j-p', ',')] : []), '\n',
      ])
      return [span('j-p', '{'), '\n', ...items, pad, span('j-p', '}')]
    }
    return [String(node)]
  }

  return walk(value, 0)
}

interface CodeEditorProps {
  label: string
  value: string
  onChange: (value: string) => void
  minLines?: number
}

export function CodeEditor({ label, value, onChange, minLines = 10 }: CodeEditorProps) {
  const lines = Math.max(value.split('\n').length, minLines)
  return (
    <div className="editor">
      <div className="gutter" aria-hidden="true">{Array.from({ length: lines }, (_, i) => i + 1).join('\n')}</div>
      <textarea spellCheck={false} aria-label={label} value={value} onChange={(e) => onChange(e.target.value)} />
    </div>
  )
}

import { useEffect, useState } from 'react'
import { Button } from './Button'

export interface KeyValueRow {
  id: string
  enabled: boolean
  key: string
  value: string
  description?: string
}

type EditableField = 'key' | 'value' | 'description'

interface KeyValueEditorProps {
  itemLabel: string
  rows: readonly KeyValueRow[]
  onChange: (rows: KeyValueRow[]) => void
  withDescription?: boolean
}

export const newRowId = () => crypto.randomUUID()

export function KeyValueEditor({ itemLabel, rows, onChange, withDescription = false }: KeyValueEditorProps) {
  const [focusTarget, setFocusTarget] = useState<{ id: string; field: EditableField } | null>(null)

  useEffect(() => {
    if (!focusTarget) return
    const input = document.querySelector<HTMLInputElement>(`[data-row="${focusTarget.id}"][data-field="${focusTarget.field}"]`)
    input?.focus()
    input?.setSelectionRange(input.value.length, input.value.length)
    setFocusTarget(null)
  }, [focusTarget])

  const update = (id: string, patch: Partial<KeyValueRow>) =>
    onChange(rows.map((r) => (r.id === id ? { ...r, ...patch } : r)))

  function addFromNewRow(field: EditableField, text: string) {
    const row: KeyValueRow = { id: newRowId(), enabled: true, key: '', value: '', ...(withDescription ? { description: '' } : {}), [field]: text }
    onChange([...rows, row])
    setFocusTarget({ id: row.id, field })
  }

  const remove = (id: string) => onChange(rows.filter((r) => r.id !== id))

  return (
    <table className="kv">
      <thead>
        <tr>
          <th><span className="sr-only">Enabled</span></th>
          <th>Key</th>
          <th>Value</th>
          {withDescription && <th className="hide-sm">Description</th>}
          <th style={{ width: 40 }}><span className="sr-only">Remove</span></th>
        </tr>
      </thead>
      <tbody>
        {rows.map((row, i) => {
          const name = row.key || `${itemLabel} ${i + 1}`
          return (
            <tr key={row.id} className={row.enabled ? undefined : 'off'}>
              <td>
                <input type="checkbox" className="check" checked={row.enabled} aria-label={`Send ${name}`}
                  onChange={(e) => update(row.id, { enabled: e.target.checked })} />
              </td>
              <td>
                <input type="text" value={row.key} aria-label={`${itemLabel} ${i + 1} name`} spellCheck={false}
                  data-row={row.id} data-field="key" onChange={(e) => update(row.id, { key: e.target.value })} />
              </td>
              <td>
                <input type="text" value={row.value} aria-label={`${name} value`} spellCheck={false}
                  data-row={row.id} data-field="value" onChange={(e) => update(row.id, { value: e.target.value })} />
              </td>
              {withDescription && (
                <td className="hide-sm">
                  <input type="text" value={row.description ?? ''} placeholder="—" aria-label={`${name} description`}
                    data-row={row.id} data-field="description" onChange={(e) => update(row.id, { description: e.target.value })} />
                </td>
              )}
              <td style={{ textAlign: 'center' }}>
                <Button variant="ghost" size="sm" icon="trash" aria-label={`Remove ${name}`} onClick={() => remove(row.id)} />
              </td>
            </tr>
          )
        })}
        <tr>
          <td />
          <td><input type="text" value="" placeholder="Add key" aria-label={`New ${itemLabel.toLowerCase()} name`} spellCheck={false}
            onChange={(e) => addFromNewRow('key', e.target.value)} /></td>
          <td><input type="text" value="" placeholder="Value" aria-label={`New ${itemLabel.toLowerCase()} value`} spellCheck={false}
            onChange={(e) => addFromNewRow('value', e.target.value)} /></td>
          {withDescription && <td className="hide-sm" />}
          <td />
        </tr>
      </tbody>
    </table>
  )
}

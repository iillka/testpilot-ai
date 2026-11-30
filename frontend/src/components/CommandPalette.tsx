import { useEffect, useRef, useState, type KeyboardEvent } from 'react'
import { Icon, type IconName } from './Icon'

export interface PaletteCommand {
  group: 'Pages' | 'Actions'
  label: string
  icon: IconName
  shortcut?: string
  run: () => void
}

interface CommandPaletteProps {
  commands: PaletteCommand[]
  onClose: () => void
}

export function CommandPalette({ commands, onClose }: CommandPaletteProps) {
  const [query, setQuery] = useState('')
  const [selected, setSelected] = useState(0)
  const inputRef = useRef<HTMLInputElement>(null)

  const matches = commands.filter((c) => c.label.toLowerCase().includes(query.trim().toLowerCase()))
  const active = Math.min(selected, Math.max(0, matches.length - 1))

  useEffect(() => {
    const previous = document.activeElement as HTMLElement | null
    inputRef.current?.focus()
    return () => previous?.focus?.()
  }, [])

  function run(index: number) {
    const command = matches[index]
    onClose()
    command?.run()
  }

  function onKeyDown(event: KeyboardEvent<HTMLInputElement>) {
    if (event.key === 'ArrowDown') {
      event.preventDefault()
      setSelected(Math.min(active + 1, matches.length - 1))
    } else if (event.key === 'ArrowUp') {
      event.preventDefault()
      setSelected(Math.max(active - 1, 0))
    } else if (event.key === 'Enter') {
      event.preventDefault()
      run(active)
    }
  }

  return (
    <div className="palette on" role="dialog" aria-modal="true" aria-label="Command palette">
      <div className="palette-input">
        <Icon name="search" className="icon muted" />
        <input
          ref={inputRef}
          placeholder="Search requests, pages and commands…"
          aria-label="Search commands"
          autoComplete="off"
          value={query}
          onChange={(e) => { setQuery(e.target.value); setSelected(0) }}
          onKeyDown={onKeyDown}
        />
        <kbd>esc</kbd>
      </div>
      <div className="palette-list" role="listbox" aria-label="Commands">
        {matches.length === 0 ? (
          <div className="empty" style={{ padding: 24 }}>No matches for “{query}”</div>
        ) : (
          matches.map((command, i) => (
            <div key={command.label}>
              {(i === 0 || matches[i - 1].group !== command.group) && (
                <div className="palette-group label">{command.group}</div>
              )}
              <div
                className="palette-item"
                role="option"
                aria-selected={i === active}
                onMouseMove={() => i !== active && setSelected(i)}
                onClick={() => run(i)}
              >
                <Icon name={command.icon} className="icon muted" />
                {command.label}
                {command.shortcut && <kbd>{command.shortcut}</kbd>}
              </div>
            </div>
          ))
        )}
      </div>
    </div>
  )
}

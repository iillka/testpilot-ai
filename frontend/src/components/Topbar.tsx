import { Icon } from './Icon'

interface TopbarProps {
  title: string
  aiOpen: boolean
  onOpenNav: () => void
  onOpenPalette: () => void
  onToggleAi: () => void
}

export function Topbar({ title, aiOpen, onOpenNav, onOpenPalette, onToggleAi }: TopbarProps) {
  return (
    <header className="topbar">
      <button className="btn btn-ghost btn-icon menu-btn" type="button" aria-label="Open navigation" onClick={onOpenNav}>
        <Icon name="menu" />
      </button>
      <div className="crumbs">
        <b>{title}</b>
      </div>
      <button className="cmdk-btn" type="button" aria-label="Search and run commands" onClick={onOpenPalette}>
        <Icon name="search" />
        <span className="lbl grow" style={{ textAlign: 'left' }}>Search or run a command</span>
        <kbd>⌘K</kbd>
      </button>
      <button className="btn btn-ai" type="button" aria-pressed={aiOpen} aria-controls="aiPanel" onClick={onToggleAi}>
        <Icon name="ai-pulse" />
        <span className="hide-sm">Assistant</span>
      </button>
    </header>
  )
}

import type { KeyboardEvent, ReactNode } from 'react'

export interface TabItem<T extends string> {
  id: T
  label: string
  count?: number
}

interface TabsProps<T extends string> {
  label: string
  idPrefix: string
  tabs: readonly TabItem<T>[]
  value: T
  onChange: (id: T) => void
  children?: ReactNode
}

export const tabId = (prefix: string, id: string) => `${prefix}-tab-${id}`
export const panelId = (prefix: string) => `${prefix}-panel`

export function Tabs<T extends string>({ label, idPrefix, tabs, value, onChange, children }: TabsProps<T>) {
  function onKeyDown(event: KeyboardEvent<HTMLButtonElement>) {
    const index = tabs.findIndex((t) => t.id === value)
    const last = tabs.length - 1
    const next =
      event.key === 'ArrowRight' ? (index === last ? 0 : index + 1)
      : event.key === 'ArrowLeft' ? (index === 0 ? last : index - 1)
      : event.key === 'Home' ? 0
      : event.key === 'End' ? last
      : null
    if (next === null) return
    event.preventDefault()
    onChange(tabs[next].id)
    document.getElementById(tabId(idPrefix, tabs[next].id))?.focus()
  }

  return (
    <div className="tabs">
      <div role="tablist" aria-label={label} style={{ display: 'contents' }}>
        {tabs.map((tab) => {
          const selected = tab.id === value
          return (
            <button
              key={tab.id}
              id={tabId(idPrefix, tab.id)}
              className="tab"
              type="button"
              role="tab"
              aria-selected={selected}
              aria-controls={panelId(idPrefix)}
              tabIndex={selected ? 0 : -1}
              onClick={() => onChange(tab.id)}
              onKeyDown={onKeyDown}
            >
              {tab.label}
              {tab.count != null && tab.count > 0 && <>{' '}<span className="n">{tab.count}</span></>}
            </button>
          )
        })}
      </div>
      {children && <><span className="spacer" />{children}</>}
    </div>
  )
}

interface TabPanelProps {
  idPrefix: string
  value: string
  className?: string
  children: ReactNode
}

export function TabPanel({ idPrefix, value, className, children }: TabPanelProps) {
  return (
    <div role="tabpanel" id={panelId(idPrefix)} aria-labelledby={tabId(idPrefix, value)} className={className}>
      {children}
    </div>
  )
}

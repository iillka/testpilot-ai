import type { ReactNode } from 'react'

interface EmptyStateProps {
  illustration: string
  title: string
  children?: ReactNode
  action?: ReactNode
  variant?: 'card' | 'plain' | 'pane'
}

export function EmptyState({ illustration, title, children, action, variant = 'plain' }: EmptyStateProps) {
  const content = (
    <>
      <img src={illustration} alt="" />
      <h3>{title}</h3>
      {children && <p>{children}</p>}
      {action && <div style={{ marginTop: 12 }}>{action}</div>}
    </>
  )
  if (variant === 'pane') return <div className="resp-empty"><div>{content}</div></div>
  return <div className={variant === 'card' ? 'card empty' : 'empty'}>{content}</div>
}

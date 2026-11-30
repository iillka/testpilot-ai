import type { ReactNode } from 'react'

interface CardProps {
  title?: string
  subtitle?: string
  actions?: ReactNode
  padded?: boolean
  className?: string
  children: ReactNode
}

export function Card({ title, subtitle, actions, padded = true, className, children }: CardProps) {
  const body = padded ? <div className="card-body">{children}</div> : children
  const classes = ['card', className].filter(Boolean).join(' ')
  if (!title) return <div className={classes}>{body}</div>
  return (
    <section className={classes} aria-label={title}>
      <div className="card-head">
        <h2>{title}</h2>
        {subtitle && <span className="sub">{subtitle}</span>}
        {actions && <div className="row" style={{ marginLeft: 'auto' }}>{actions}</div>}
      </div>
      {body}
    </section>
  )
}

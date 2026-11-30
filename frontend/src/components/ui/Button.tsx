import type { AnchorHTMLAttributes, ButtonHTMLAttributes, ReactNode } from 'react'
import { Link } from 'react-router'
import { Icon, type IconName } from '../Icon'

export type ButtonVariant = 'default' | 'primary' | 'ai' | 'ghost'

interface ButtonLookProps {
  variant?: ButtonVariant
  size?: 'md' | 'sm'
  icon?: IconName
  tooltip?: string
  children?: ReactNode
}

function buttonClass({ variant = 'default', size = 'md', children, tooltip, loading, className }: ButtonLookProps & { loading?: boolean; className?: string }) {
  return [
    'btn',
    variant !== 'default' && `btn-${variant}`,
    size === 'sm' && 'btn-sm',
    children == null && 'btn-icon',
    tooltip && 'tooltip',
    loading && 'loading',
    className,
  ].filter(Boolean).join(' ')
}

function Content({ icon, size, children }: ButtonLookProps) {
  return (
    <>
      {icon && <Icon name={icon} className={size === 'sm' ? 'icon icon-sm' : 'icon'} />}
      {children}
    </>
  )
}

type ButtonProps = ButtonLookProps & ButtonHTMLAttributes<HTMLButtonElement> & {
  loading?: boolean
}

export function Button({ variant, size, icon, tooltip, loading = false, children, className, type = 'button', onClick, ...rest }: ButtonProps) {
  return (
    <button
      type={type}
      className={buttonClass({ variant, size, children, tooltip, loading, className })}
      data-tip={tooltip}
      aria-disabled={loading || undefined}
      aria-busy={loading || undefined}
      onClick={loading ? (event) => event.preventDefault() : onClick}
      {...rest}
    >
      <Content icon={loading && !icon ? 'timer' : icon} size={size}>{children}</Content>
    </button>
  )
}

type ButtonLinkProps = ButtonLookProps & Omit<AnchorHTMLAttributes<HTMLAnchorElement>, 'href'> & { to: string }

export function ButtonLink({ variant, size, icon, tooltip, children, className, to, ...rest }: ButtonLinkProps) {
  return (
    <Link to={to} className={buttonClass({ variant, size, children, tooltip, className })} data-tip={tooltip} {...rest}>
      <Content icon={icon} size={size}>{children}</Content>
    </Link>
  )
}

import { NavLink } from 'react-router'
import { useTheme } from '../hooks/useTheme'
import { PAGE_ROUTES } from '../routes'
import { Icon } from './Icon'

interface SidebarProps {
  onNavigate: () => void
}

export function Sidebar({ onNavigate }: SidebarProps) {
  const { resolved, toggle } = useTheme()
  const nextTheme = resolved === 'dark' ? 'light' : 'dark'

  return (
    <aside className="sidebar" aria-label="Primary">
      <div className="brand">
        <svg className="brand-mark" viewBox="0 0 48 48" fill="none" aria-hidden="true">
          <path d="M6 26h8l5-11 7 19 5-12 4 4h7" stroke="currentColor" strokeWidth="3.5" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
        <span className="brand-word">testpilot<span>.ai</span></span>
      </div>

      <nav className="nav" aria-label="Main">
        {PAGE_ROUTES.map((route) => (
          <NavLink key={route.id} to={route.path} onClick={onNavigate}>
            <Icon name={route.icon} />
            {route.navLabel}
          </NavLink>
        ))}
      </nav>

      <div className="grow" aria-hidden="true" />

      <div className="sidebar-foot">
        <span className="avatar" aria-hidden="true">LU</span>
        <span className="grow" style={{ fontWeight: 500 }}>Local user</span>
        <button
          className="btn btn-ghost btn-icon tooltip"
          type="button"
          aria-label="Toggle theme"
          data-tip={`Switch to ${nextTheme}`}
          onClick={toggle}
        >
          <Icon name={resolved === 'dark' ? 'sun' : 'moon'} />
        </button>
      </div>
    </aside>
  )
}

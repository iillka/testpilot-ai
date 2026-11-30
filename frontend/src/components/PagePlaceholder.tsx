import { EmptyState } from './ui/EmptyState'

interface PagePlaceholderProps {
  title: string
  subtitle: string
  illustration: string
}

export function PagePlaceholder({ title, subtitle, illustration }: PagePlaceholderProps) {
  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>{title}</h1>
          <p>{subtitle}</p>
        </div>
      </div>
      <EmptyState variant="card" illustration={illustration} title="Coming soon">
        The app shell, navigation and themes are ready; page content comes next.
      </EmptyState>
    </div>
  )
}

interface SkeletonProps {
  widths?: readonly number[]
  label?: string
}

export function Skeleton({ widths = [70, 45, 60, 30, 52], label = 'Loading…' }: SkeletonProps) {
  return (
    <div role="status">
      <span className="sr-only">{label}</span>
      {widths.map((w, i) => <div key={i} className="skeleton" style={{ width: `${w}%` }} aria-hidden="true" />)}
    </div>
  )
}

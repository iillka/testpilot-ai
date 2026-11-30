import { useId, type ReactNode } from 'react'

interface FieldIds {
  id: string
  describedBy: string | undefined
}

interface FieldProps {
  label: string
  hint?: ReactNode
  children: (ids: FieldIds) => ReactNode
}

export function Field({ label, hint, children }: FieldProps) {
  const id = useId()
  const hintId = `${id}-hint`
  return (
    <div className="field">
      <span><label htmlFor={id}>{label}</label></span>
      {children({ id, describedBy: hint ? hintId : undefined })}
      {hint && <small id={hintId}>{hint}</small>}
    </div>
  )
}

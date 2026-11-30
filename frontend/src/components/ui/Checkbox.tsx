import type { InputHTMLAttributes } from 'react'

export type BoxProps = Omit<InputHTMLAttributes<HTMLInputElement>, 'type' | 'onChange'> & {
  checked: boolean
  onChange: (checked: boolean) => void
}

export function Checkbox({ checked, onChange, className, ...rest }: BoxProps) {
  return (
    <input
      type="checkbox"
      className={['check', className].filter(Boolean).join(' ')}
      checked={checked}
      onChange={(e) => onChange(e.target.checked)}
      {...rest}
    />
  )
}

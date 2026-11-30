import type { BoxProps } from './Checkbox'

export function Switch({ checked, onChange, className, ...rest }: BoxProps) {
  return (
    <input
      type="checkbox"
      role="switch"
      className={['switch', className].filter(Boolean).join(' ')}
      checked={checked}
      onChange={(e) => onChange(e.target.checked)}
      {...rest}
    />
  )
}

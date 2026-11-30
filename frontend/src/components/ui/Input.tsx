import type { InputHTMLAttributes } from 'react'

type InputProps = InputHTMLAttributes<HTMLInputElement> & {
  mono?: boolean
}

export function Input({ mono = false, className, ...rest }: InputProps) {
  return <input className={['input', mono && 'mono', className].filter(Boolean).join(' ')} {...rest} />
}
